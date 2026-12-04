"""TRACKING (every 2 min): swaps + LP Mint/Burn for each open pool epoch.
Primary: Uniswap subgraphs (one aliased query per protocol per cycle, paginated by timestamp).
Fallback: eth_getLogs over free public RPCs. Durable cursors = (block, log_index) per stream; gaps recorded."""
import logging, time
from common import CHAIN, STABLES, WBTC, WETH, get_logs, graph, kv_get, kv_set, now_iso, record_error, rpc, SourceError
from chain import pool_state, quote_usd_now

log = logging.getLogger("tracking")
PAGE = 1000
MAX_LAG_BLOCKS = 100          # subgraph further behind chain head than this (~20 min) -> use RPC
RPC_MAX_BLOCKS = 700          # per cycle (~2.3h of chain), enough to backfill a new epoch in one pass
LOG_BLOCKS, LOG_ADDRS = 100, 10   # free-RPC limits: drpc <=100 blocks/call, publicnode <=10 addresses/call
BACKFILL_SECONDS = 7200       # a new epoch starts 2h before pot entry, so the 120m readings packet is full at once

TOPICS = {   # topic0 -> (family, kind); family v3 covers Uniswap v3 AND PancakeSwap v3 Mint/Burn (identical events)
    "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67": ("v3", "swap"),
    "0x19b47279256b2a23a1665c810c8d55a1758940ee09377d4f8d26497a3577dc83": ("pcs_v3", "swap"),  # + protocolFeesToken0/1
    "0x7a53080ba414158be7ec69b987b5fb7d07dee101fe85488f0853ae16239d0bde": ("v3", "mint"),
    "0x0c396cd989a39f4459b5fa1aed6a9a8dcdbc45908acfd67e028cd568da98982c": ("v3", "burn"),
    "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822": ("v2", "swap"),
    "0x4c209b5fc8ad50758f13e2e1088ba56a560dff690a1c6fef26394f4c03821c4f": ("v2", "mint"),
    "0xdccd412f0b1252819cb1fd330b93224ca42612892bb3f4f789976e6d81936496": ("v2", "burn"),
}
FAMILY = {"v2": "v2", "v3": "v3", "pcs_v3": "v3"}     # pool protocol -> event family for Mint/Burn


def topic_ok(proto, fam, kind):
    if kind == "swap":
        return fam == proto
    return FAMILY[proto] == fam


TX = "transaction{ id blockNumber } timestamp logIndex"
FIELDS = {
    ("v3", "swap"): f"{TX} sender recipient origin amount0 amount1 amountUSD",
    ("v3", "mint"): f"{TX} owner sender origin amount amount0 amount1 amountUSD tickLower tickUpper",
    ("v3", "burn"): f"{TX} owner origin amount amount0 amount1 amountUSD tickLower tickUpper",
    ("v2", "swap"): f"{TX} sender from to amount0In amount1In amount0Out amount1Out amountUSD",
    ("v2", "mint"): f"{TX} sender to liquidity amount0 amount1 amountUSD",
    ("v2", "burn"): f"{TX} sender to liquidity amount0 amount1 amountUSD",
}
ENTITY = {"swap": "swaps", "mint": "mints", "burn": "burns"}
KINDS = ("swap", "mint", "burn")


# ---------- cursors & gaps ----------
def get_cursor(conn, stream, ep):
    r = conn.execute("SELECT * FROM cursors WHERE stream=?", (stream,)).fetchone()
    if r:
        return dict(r)
    c = dict(stream=stream, epoch_id=ep["epoch_id"], pool=ep["pool"], block=0, log_index=-1,
             block_ts=ep["start_ts"] - BACKFILL_SECONDS, source="init", ts=now_iso())
    conn.execute("INSERT INTO cursors VALUES(:stream,:epoch_id,:pool,:block,:log_index,:block_ts,:source,:ts)", c)
    return c


def set_cursor(conn, cur, block, li, bts, source):
    conn.execute("UPDATE cursors SET block=?, log_index=?, block_ts=?, source=?, ts=? WHERE stream=?",
                 (block, li, bts, source, now_iso(), cur["stream"]))
    cur.update(block=block, log_index=li, block_ts=bts)
    resolve_gaps(conn, cur, source)


def resolve_gaps(conn, cur, source):
    """A successful fetch from the cursor onward covers any open gap on this stream."""
    conn.execute("""UPDATE gaps SET resolved_ts=?, resolution=?, to_block=?, to_ts=?
                    WHERE stream=? AND resolved_ts IS NULL""",
                 (now_iso(), "backfilled:" + source, cur["block"], cur["block_ts"], cur["stream"]))


def open_gap(conn, cur, reason, source, to_block=None, to_ts=None, resolved=None):
    if resolved is None and conn.execute("SELECT 1 FROM gaps WHERE stream=? AND resolved_ts IS NULL",
                                         (cur["stream"],)).fetchone():
        return
    conn.execute("""INSERT INTO gaps(stream,pool,from_block,from_ts,to_block,to_ts,reason,opened_ts,resolved_ts,resolution,source)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                 (cur["stream"], cur["pool"], cur["block"], cur["block_ts"], to_block, to_ts, reason, now_iso(),
                  now_iso() if resolved else None, resolved, source))


# ---------- normalisation (shared by subgraph + RPC paths) ----------
def quote_usd(conn, quote):
    return quote_usd_now(conn, quote)


def norm_swap(ep, a0, a1, usd_sub, qusd):
    """a0/a1 are pool deltas (positive = into pool), already decimal-scaled."""
    at, aq = (a0, a1) if ep["token_is0"] else (a1, a0)
    tok, q = abs(at), abs(aq)
    side = "sell" if at > 0 else "buy"                  # token into pool = trader sold it
    usd = usd_sub if usd_sub and usd_sub > 0 else (q * qusd if qusd else None)
    return dict(side=side, token_amount=tok, quote_amount=q, usd_value=usd,
                exec_price=(q / tok) if tok else None, exec_price_usd=(usd / tok) if (usd and tok) else None)


def norm_lp(ep, a0, a1, usd_sub, qusd, tok_usd=None):
    """LP USD = token side x token price + quote side x quote price (both sides; v3 positions can be one-sided)."""
    at, aq = (a0, a1) if ep["token_is0"] else (a1, a0)
    if usd_sub and usd_sub > 0:
        usd = usd_sub
    elif qusd and tok_usd:
        usd = abs(aq) * qusd + abs(at) * tok_usd
    else:
        usd = None
    return dict(token_amount=abs(at), quote_amount=abs(aq), usd_value=usd)


def insert_swap(conn, ep, block, bts, tx, li, n, sender, recipient, origin, source):
    conn.execute("""INSERT OR IGNORE INTO swaps(chain,block,block_ts,tx_hash,log_index,pool,protocol,epoch_id,side,token_amount,
                    quote_amount,usd_value,exec_price,exec_price_usd,sender,recipient,origin,source,ts)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (CHAIN, block, bts, tx, li, ep["pool"], ep["protocol"], ep["epoch_id"], n["side"], n["token_amount"],
                  n["quote_amount"], n["usd_value"], n["exec_price"], n["exec_price_usd"], sender, recipient, origin,
                  source, now_iso()))


def insert_lp(conn, ep, kind, block, bts, tx, li, n, liq, tl, tu, owner, sender, recipient, origin, source):
    conn.execute("""INSERT OR IGNORE INTO lp_events(chain,block,block_ts,tx_hash,log_index,pool,protocol,epoch_id,kind,token_amount,
                    quote_amount,usd_value,liquidity,tick_lower,tick_upper,owner,sender,recipient,origin,source,ts)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (CHAIN, block, bts, tx, li, ep["pool"], ep["protocol"], ep["epoch_id"], kind, n["token_amount"],
                  n["quote_amount"], n["usd_value"], liq, tl, tu, owner, sender, recipient, origin, source, now_iso()))


def f(x):
    return float(x) if x not in (None, "") else 0.0


def store_subgraph_row(conn, ep, kind, r, qusd, source):
    block, bts, tx = int(r["transaction"]["blockNumber"]), int(r["timestamp"]), r["transaction"]["id"]
    li = int(r["logIndex"]) if r.get("logIndex") is not None else -1
    proto = ep["protocol"]
    if kind == "swap":
        if proto == "v3":
            a0, a1 = f(r["amount0"]), f(r["amount1"])
            sender, recipient, origin = r["sender"], r["recipient"], r["origin"]
        else:
            a0, a1 = f(r["amount0In"]) - f(r["amount0Out"]), f(r["amount1In"]) - f(r["amount1Out"])
            sender, recipient, origin = r["sender"], r["to"], r["from"]
        insert_swap(conn, ep, block, bts, tx, li, norm_swap(ep, a0, a1, f(r["amountUSD"]), qusd),
                    sender, recipient, origin, source)
    else:
        n = norm_lp(ep, f(r["amount0"]), f(r["amount1"]), f(r.get("amountUSD")), qusd)
        if proto == "v3":
            insert_lp(conn, ep, kind, block, bts, tx, li, n, r["amount"], int(r["tickLower"]), int(r["tickUpper"]),
                      r["owner"], r.get("sender"), None, r["origin"], source)
        else:   # v2 Mint/Burn carry no origin in the subgraph
            insert_lp(conn, ep, kind, block, bts, tx, li, n, r["liquidity"], None, None,
                      r["to"] if kind == "mint" else None, r["sender"], r["to"] if kind == "burn" else None, None, source)
    return block, li, bts


# ---------- subgraph path ----------
def _q(proto, kind, alias, pool, ts):
    pf = "pool" if proto == "v3" else "pair"
    return (f'{alias}: {ENTITY[kind]}(first:{PAGE}, orderBy: timestamp, orderDirection: asc, '
            f'where:{{{pf}: "{pool}", timestamp_gte: "{ts}"}}){{ {FIELDS[(proto, kind)]} }}')


def _apply_page(conn, ep, cur, kind, rows, qusd, source):
    rows = sorted(rows, key=lambda r: (int(r["transaction"]["blockNumber"]), int(r["logIndex"] or -1)))
    last = (cur["block"], cur["log_index"], cur["block_ts"])
    for r in rows:
        key = (int(r["transaction"]["blockNumber"]), int(r["logIndex"] or -1))
        if key <= (cur["block"], cur["log_index"]):
            continue
        last = store_subgraph_row(conn, ep, kind, r, qusd, source)
    return last


def subgraph_cycle(conn, proto, eps):
    src = "graph:" + proto
    parts, streams = [], {}
    for i, ep in enumerate(eps):
        for kind in KINDS:
            cur = get_cursor(conn, f"{kind}:{ep['epoch_id']}", ep)
            alias = f"{kind[0]}{i}"
            streams[alias] = (ep, kind, cur)
            parts.append(_q(proto, kind, alias, ep["pool"], cur["block_ts"]))
    extra = ' bundle(id:"1"){ ethPriceUSD }' if proto == "v3" else ""
    data = graph(proto, "{ _meta { block { number } }%s %s }" % (extra, " ".join(parts)))
    meta_block = data["_meta"]["block"]["number"]
    if proto == "v3":
        kv_set(conn, "eth_usd", float(data["bundle"]["ethPriceUSD"]), "graph:v3:bundle")
    try:
        lag = int(rpc("eth_blockNumber", [])[0], 16) - meta_block
    except SourceError:
        lag = None                      # can't measure lag; trust the subgraph this cycle
    kv_set(conn, f"lag:{proto}", lag, "rpc")
    if lag is not None and lag > MAX_LAG_BLOCKS:
        raise SourceError(f"subgraph {proto} lagging {lag} blocks behind chain head")
    total = 0
    for alias, (ep, kind, cur) in streams.items():
        rows = data[alias]
        qusd = quote_usd(conn, ep["quote_token"])
        conn.execute("BEGIN")
        try:
            while True:
                b, li, bts = _apply_page(conn, ep, cur, kind, rows, qusd, src)
                total += len(rows)
                if (b, li) != (cur["block"], cur["log_index"]):
                    set_cursor(conn, cur, b, li, bts, src)
                if len(rows) < PAGE:
                    break
                ts_min, ts_max = int(rows[0]["timestamp"]), int(rows[-1]["timestamp"])
                next_ts = ts_max
                if ts_min == ts_max:           # a full page inside one second: cannot page further by timestamp
                    open_gap(conn, cur, f">{PAGE} {kind} events at ts {ts_max}", src, resolved="unrecoverable_page_limit")
                    next_ts = ts_max + 1
                    cur["block_ts"] = next_ts
                rows = graph(proto, "{ %s }" % _q(proto, kind, "x", ep["pool"], next_ts))["x"]
            resolve_gaps(conn, cur, src)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return total, meta_block


# ---------- RPC fallback path ----------
def _word(data, i):
    return int(data[2 + 64 * i: 2 + 64 * (i + 1)], 16)


def _signed(v, bits=256):
    return v - (1 << bits) if v >= (1 << (bits - 1)) else v


def _addr(topic_or_word):
    return "0x" + topic_or_word[-40:].lower()


def rpc_cycle(conn, eps):
    head = int(rpc("eth_blockNumber", [])[0], 16) - 2
    now = int(time.time())
    curs = {}
    for ep in eps:
        for kind in KINDS:
            c = get_cursor(conn, f"{kind}:{ep['epoch_id']}", ep)
            if c["block"] == 0:   # never ingested: estimate start block from timestamp (12s blocks, safety margin)
                c["block"] = max(0, head - (now - c["block_ts"]) // 12 - 25)
            curs[(ep["pool"], kind)] = c
    lo = min(c["block"] for c in curs.values())
    if head - lo > 7200:          # >24h behind: don't try to swallow it in one cycle, record the hole
        for c in curs.values():
            if head - c["block"] > 7200:
                open_gap(conn, c, "cursor >24h behind head; skipped to head-7200", "rpc",
                         to_block=head - 7200, resolved="unrecoverable_skip")
                c["block"], c["log_index"] = head - 7200, -1
        lo = head - 7200
    hi = min(head, lo + RPC_MAX_BLOCKS)
    by_pool = {ep["pool"]: ep for ep in eps}
    logs, used = get_logs(list(by_pool), [list(TOPICS)], lo, hi, archive=(head - lo > 100))
    def fresh(l):     # log not yet ingested for its stream
        fam_kind = TOPICS.get(l["topics"][0])
        ep_ = by_pool.get(l["address"].lower())
        if not fam_kind or not ep_ or not topic_ok(ep_["protocol"], *fam_kind):
            return False
        c = curs[(ep_["pool"], fam_kind[1])]
        return (int(l["blockNumber"], 16), int(l["logIndex"], 16)) > (c["block"], c["log_index"])
    logs = [l for l in logs if fresh(l)]
    blocks = {}
    for b in sorted({int(l["blockNumber"], 16) for l in logs}):
        blk, _ = rpc("eth_getBlockByNumber", [hex(b), True], archive=(head - b > 100))
        blocks[b] = (int(blk["timestamp"], 16), {t["hash"]: t["from"].lower() for t in blk["transactions"]})
    src = "+".join(used) or "rpc"
    tok_px = {r[0]: r[1] for r in conn.execute(
        "SELECT epoch_id, price_usd FROM price_obs o WHERE obs_ts=(SELECT max(obs_ts) FROM price_obs WHERE epoch_id=o.epoch_id)")}
    conn.execute("BEGIN")
    try:
        n = 0
        for l in sorted(logs, key=lambda l: (int(l["blockNumber"], 16), int(l["logIndex"], 16))):
            fam, kind = TOPICS[l["topics"][0]]
            ep = by_pool.get(l["address"].lower())
            if not ep or not topic_ok(ep["protocol"], fam, kind):
                continue
            cur = curs[(ep["pool"], kind)]
            b, li = int(l["blockNumber"], 16), int(l["logIndex"], 16)
            if (b, li) <= (cur["block"], cur["log_index"]):
                continue
            bts, origins = blocks[b]
            tx, d, t = l["transactionHash"], l["data"], l["topics"]
            dt, dq = (ep["token_decimals"], ep["quote_decimals"]) if ep["token_is0"] else (ep["quote_decimals"], ep["token_decimals"])
            s0, s1 = 10 ** dt, 10 ** dq      # scale for amount0 / amount1
            qusd = quote_usd(conn, ep["quote_token"])
            if kind == "swap":
                if fam in ("v3", "pcs_v3"):   # pcs_v3 data = v3 words + protocolFeesToken0/1 (ignored here)
                    a0, a1 = _signed(_word(d, 0)) / s0, _signed(_word(d, 1)) / s1
                else:
                    a0 = (_word(d, 0) - _word(d, 2)) / s0
                    a1 = (_word(d, 1) - _word(d, 3)) / s1
                insert_swap(conn, ep, b, bts, tx, li, norm_swap(ep, a0, a1, None, qusd), _addr(t[1]), _addr(t[2]),
                            origins.get(tx), src)
            elif fam == "v3":
                tl, tu = _signed(int(t[2], 16)), _signed(int(t[3], 16))
                if kind == "mint":
                    sender, liq, a0, a1 = _addr(d[2:66]), _word(d, 1), _word(d, 2) / s0, _word(d, 3) / s1
                else:
                    sender, liq, a0, a1 = None, _word(d, 0), _word(d, 1) / s0, _word(d, 2) / s1
                insert_lp(conn, ep, kind, b, bts, tx, li, norm_lp(ep, a0, a1, None, qusd, tok_px.get(ep["epoch_id"])), str(liq), tl, tu,
                          _addr(t[1]), sender, None, origins.get(tx), src)
            else:
                a0, a1 = _word(d, 0) / s0, _word(d, 1) / s1
                insert_lp(conn, ep, kind, b, bts, tx, li, norm_lp(ep, a0, a1, None, qusd, tok_px.get(ep["epoch_id"])), None, None, None,
                          None, _addr(t[1]), _addr(t[2]) if kind == "burn" else None, origins.get(tx), src)
            n += 1
        hi_ts = blocks[hi][0] if hi in blocks else int(rpc("eth_getBlockByNumber", [hex(hi), False])[0]["timestamp"], 16)
        END = 1 << 30                     # log_index sentinel = "whole block scanned"
        for c in curs.values():           # every stream is complete through block `hi`
            if (hi, END) > (c["block"], c["log_index"]):
                set_cursor(conn, c, hi, END, hi_ts, src)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return n, lo, hi


def observe_prices(conn, eps):
    """2-minute observation: live pool price + reserves for every open epoch (one multicall)."""
    head = int(rpc("eth_blockNumber", [])[0], 16)
    pools = [dict(pool=e["pool"], protocol="v2" if e["protocol"] == "v2" else "v3", token=e["token"],
                  quote=e["quote_token"], token_is0=e["token_is0"], token_decimals=e["token_decimals"],
                  quote_decimals=e["quote_decimals"]) for e in eps]
    st = pool_state(pools)
    now, ts = int(time.time()), now_iso()
    conn.execute("BEGIN")
    for e in eps:
        s = st.get(e["pool"]) or {}
        qusd = quote_usd(conn, e["quote_token"])
        pq = s.get("price_quote")
        pu = pq * qusd if (pq and qusd) else None
        liq = (s["quote_bal"] * qusd + s["token_bal"] * pu) if (pu and s.get("quote_bal") is not None
                                                               and s.get("token_bal") is not None) else None
        conn.execute("INSERT OR REPLACE INTO price_obs VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (e["epoch_id"], now, head, pq, pu, s.get("token_bal"), s.get("quote_bal"), liq,
                      "rpc:multicall(slot0|getReserves,balanceOf)", ts))
    conn.execute("COMMIT")


def run(conn):
    eps = [dict(r) for r in conn.execute("SELECT * FROM pool_epochs WHERE end_ts IS NULL").fetchall()]
    if not eps:
        log.warning("no open epochs (pot not built yet)")
        return
    try:
        n, lo, hi = rpc_cycle(conn, eps)
        log.info("rpc: %d events, blocks %d-%d, %d pools", n, lo, hi, len(eps))
    except Exception as e:
        record_error(conn, "tracking", "rpc", e)
        uni = [e for e in eps if e["protocol"] in ("v2", "v3")]
        for proto in ("v3", "v2"):
            pe = [e for e in uni if e["protocol"] == proto]
            if not pe:
                continue
            try:
                n, mb = subgraph_cycle(conn, proto, pe)
                log.info("%s subgraph fallback: %d rows for %d pools", proto, n, len(pe))
            except Exception as e2:
                record_error(conn, "tracking", "graph:" + proto, e2)
                for ep in pe:
                    for kind in KINDS:
                        open_gap(conn, get_cursor(conn, f"{kind}:{ep['epoch_id']}", ep), "RPC and subgraph both failed",
                                 "rpc+graph")
        for ep in eps:
            if ep["protocol"] == "pcs_v3":
                for kind in KINDS:
                    open_gap(conn, get_cursor(conn, f"{kind}:{ep['epoch_id']}", ep),
                             "RPC failed; no PancakeSwap subgraph fallback", "rpc")
    try:
        observe_prices(conn, eps)
    except Exception as e:
        record_error(conn, "tracking", "observe", e)
