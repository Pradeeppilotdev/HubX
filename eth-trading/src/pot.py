"""POT (hourly): GMGN nominates -> factories prove pools -> Picker gates -> rotation with hysteresis.
Majors (ETH, BTC, GOLD) are tracked as benchmarks outside the pot; pegged/wrapped copies are grouped, never pot entries."""
import json, logging, math, statistics, time
from collections import defaultdict
from common import (CHAIN, WETH, WBTC, get_logs, graph, is_stable, kv_get, kv_set, now_iso, record_error, rpc)
from chain import (APPROVED_QUOTES, NATIVE, PROTO_OF, SEL, T_PAIR_CREATED, T_POOL_CREATED, V4_QUOTES, VENUES, addr_of,
                   multicall, pad_addr, pad_int, pool_state, quote_usd_now, token_meta, u, word, signed)
import gmgn, security, v4

log = logging.getLogger("pot")

# ---------------- configuration (spec defaults; all tunable) ----------------
CFG = dict(
    target=150, soft_min=100, hard_max=200,
    # original Petty Larceny Picker gates (no volume floor in either lane)
    normal_liq=5_000, normal_txns=100,
    fresh_age_min=20, fresh_liq=3_000, fresh_txns=50, fresh_window_h=24,
    residence_h=2.5, absent_runs_out=3, quiet_hours_out=6, liq_fail_runs_out=2,
    collapse_frac=0.25,            # liquidity below 25% of entry liquidity = collapse (immediate removal)
    entry_margin=1.25, entry_add=0.25,   # hysteresis: entrant score must beat weakest x1.25 + 0.25
    pool_switch_margin=1.25,       # a new authoritative pool must be 25% deeper to replace the current one
    meaningful_swap_usd=50,
)
MAJORS = {  # token -> group
    WETH: "ETH", WBTC: "BTC",
    "0x45804880de22913dafe09f4980848ece6ecbaf78": "GOLD",   # PAXG
    "0x68749665ff8d2d112fa859aa293f07a622782f38": "GOLD",   # XAUt
}
# Pegged / wrapped copies -> underlying group (never separate pot entries)
PEGGED = {
    "0x7f39c581f595b53c5cb19bd0b3f8da6c935e2ca0": "ETH", "0xae7ab96520de3a18e5e111b5eaab095312d7fe84": "ETH",  # wstETH, stETH
    "0xcd5fe23c85820f7b72d0926fc9b05b43e359b7ee": "ETH", "0xae78736cd615f374d3085123a210448e74fc6393": "ETH",  # weETH, rETH
    "0xbe9895146f7af43049ca1c1ae358b0541ea49704": "ETH", "0xbf5495efe5db9ce00f80364c8b423567e58d2110": "ETH",  # cbETH, ezETH
    "0xa1290d69c65a6fe4df752f95823fae25cb99e5a7": "ETH", "0x5e8422345238f34275888049021821e8e08caa1f": "ETH",  # rsETH, frxETH
    "0xac3e018457b222d93114458476f3e3416abbe38f": "ETH", "0xd5f7838f5c461feff7fe49ea5ebaf7728bb0adfa": "ETH",  # sfrxETH, mETH
    "0xf951e335afb289353dc249e82926178eac7ded78": "ETH", "0xa35b1b31ce002fbf2058d22f30f95d405200a15b": "ETH",  # swETH, ETHx
    "0xf1c9acdc66974dfb6decb12aa385b9cd01190e38": "ETH", "0xfae103dc9cf190ed75350761e95403b7b8afa6c0": "ETH",  # osETH, rswETH
    "0xcbb7c0000ab88b473b1f5afd9ef808440eed33bf": "BTC", "0x18084fba666a33d37592fa2633fd49a74dd93a88": "BTC",  # cbBTC, tBTC
    "0x8236a87084f8b84306f72007f36f2618a5634494": "BTC", "0x004e9c3ef86bc1ca1f0bb5c7662861ee93350568": "BTC",  # LBTC, uniBTC
    "0xc96de26018a54d51c097160568752c4e3bd6c364": "BTC", "0x657e8c867d8b37dcc18fa4caead9c45eb088c642": "BTC",  # FBTC, eBTC
    "0xf469fbd2abcd6b9de8e169d128226c0fc90a012e": "BTC", "0x7a56e1c57c7475ccf742a1832b028f0456652f97": "BTC",  # pumpBTC, SolvBTC
    "0x73e0c0d45e048d25fc26fa3159b0aa04bfa4db98": "BTC", "0x72dfb2e44f59c5ad2bafe84314e5b99a7cd5075e": "BTC",  # kBTC, cirBTC
}
PEGGED_SYMBOL_HINTS = ("STETH", "WEETH", "RETH", "CBETH", "EZETH", "RSETH", "FRXETH", "METH", "SWETH", "ETHX", "OSETH",
                       "CBBTC", "TBTC", "LBTC", "UNIBTC", "FBTC", "EBTC", "PUMPBTC", "SOLVBTC", "KBTC", "CIRBTC", "ENZOBTC")


def peg_group(token, symbol):
    if token in PEGGED:
        return PEGGED[token]
    s = (symbol or "").upper().replace(".", "")
    if s in PEGGED_SYMBOL_HINTS:
        return "BTC" if "BTC" in s else "ETH"
    return None


# ---------------- pool resolution ----------------
def resolve_pools(conn, tokens):
    """Factory lookups for every (venue, fee, approved quote). Returns {token: [pool dict, ...]} with live state."""
    meta = _meta(conn, set(tokens) | set(APPROVED_QUOTES))
    calls, keys = [], []
    for t in tokens:
        for q in APPROVED_QUOTES:
            if q == t:
                continue
            for venue, v in VENUES.items():
                for fee in v["fees"]:
                    data = (SEL["getPair"] + pad_addr(t) + pad_addr(q)) if fee is None else \
                           (SEL["getPool"] + pad_addr(t) + pad_addr(q) + pad_int(fee))
                    calls.append((v["factory"], data))
                    keys.append((t, q, venue, fee))
    res = multicall(calls)
    found = []
    for k, r in zip(keys, res):
        a = u(r)
        if a:
            found.append(dict(token=k[0], quote=k[1], venue=k[2], fee=k[3], pool="0x" + hex(a)[2:].rjust(40, "0")))
    # provenance check: pool.factory() must equal the approved factory, token0 must be min(token, quote)
    chk = multicall([c for p in found for c in ((p["pool"], SEL["factory"]), (p["pool"], SEL["token0"]))])
    pools = []
    for i, p in enumerate(found):
        f, t0 = u(chk[2 * i]), u(chk[2 * i + 1])
        fa = "0x" + hex(f)[2:].rjust(40, "0") if f else None
        t0a = "0x" + hex(t0)[2:].rjust(40, "0") if t0 else None
        if fa != VENUES[p["venue"]]["factory"] or t0a != min(p["token"], p["quote"]):
            continue                                    # unverifiable -> not approved
        p.update(protocol=PROTO_OF[p["venue"]], factory=fa, token_is0=int(t0a == p["token"]),
                 token_decimals=meta[p["token"]]["decimals"], quote_decimals=meta[p["quote"]]["decimals"])
        if p["token_decimals"] is None or p["quote_decimals"] is None:
            continue
        pools.append(p)
    pools += _v4_candidates(conn, tokens, meta)
    st = pool_state(pools, conn)
    out = defaultdict(list)
    for p in pools:
        s = st[p["pool"]]
        qusd = quote_usd_now(conn, p["quote"])
        p.update(s)
        p["price_usd"] = s["price_quote"] * qusd if (s["price_quote"] and qusd) else None
        p["liq_usd"] = (s["quote_bal"] * qusd + s["token_bal"] * p["price_usd"]) \
            if (qusd and p["price_usd"] and s["quote_bal"] is not None and s["token_bal"] is not None) else None
        out[p["token"]].append(p)
    return out, meta


V4_PER_TOKEN = 3     # v4 pools per token measured exactly (tick map), chosen by in-range depth


def _v4_candidates(conn, tokens, meta):
    """v4 pools for the tokens: authority = PoolId hashes from its key (index) + live state in the canonical
    PoolManager. Spam pools are cut cheaply: only the V4_PER_TOKEN deepest by in-range virtual quote depth (USD)
    get the exact tick-map reserve measurement."""
    cands = [p for p in v4.pools_for(conn, tokens, V4_QUOTES)
             if meta.get(p["token"], {}).get("decimals") is not None and meta.get(p["quote"], {}).get("decimals") is not None]
    if not cands:
        return []
    st = v4.state([p["pool"] for p in cands])
    by_tok = defaultdict(list)
    for p in cands:
        s = st.get(p["pool"])
        qusd = quote_usd_now(conn, p["quote"])
        if not s or not s["L"] or not qusd:
            continue
        depth = v4.virtual_quote_depth(p, s) / 10 ** meta[p["quote"]]["decimals"] * qusd
        by_tok[p["token"]].append((depth, p))
    out = []
    for t, lst in by_tok.items():
        for _, p in sorted(lst, key=lambda x: -x[0])[:V4_PER_TOKEN]:
            p.update(venue="uni_v4", protocol="v4", factory=v4.POOL_MANAGER,
                     custom_hook=v4.is_hooked(p["hooks"]), token_decimals=meta[p["token"]]["decimals"],
                     quote_decimals=meta[p["quote"]]["decimals"])
            out.append(p)
    log.info("v4: %d indexed pools pair with candidates, %d have live liquidity, %d measured", len(cands),
             sum(len(v) for v in by_tok.values()), len(out))
    return out


def _meta(conn, tokens):
    conn.execute("INSERT OR IGNORE INTO tokens(address,symbol,name,decimals,source,ts) VALUES(?,?,?,?,?,?)",
                 (NATIVE, "ETH", "native ether (Uniswap v4 currency 0x0)", 18, "constant", now_iso()))
    have = {r["address"]: {"decimals": r["decimals"], "symbol": r["symbol"]}
            for r in conn.execute("SELECT address, decimals, symbol FROM tokens WHERE decimals IS NOT NULL")}
    need = [t for t in tokens if t not in have]
    if need:
        got = token_meta(need)
        ts = now_iso()
        for t, m in got.items():
            if m["decimals"] is not None:
                conn.execute("INSERT OR REPLACE INTO tokens(address,symbol,name,decimals,source,ts) VALUES(?,?,?,?,?,?)",
                             (t, m["symbol"], None, m["decimals"], "rpc:multicall", ts))
            have[t] = m
    return have


# ---------------- 24h stats ----------------
UNI_HOURS = {
    "v3": 'query($ids:[String!],$t:Int!,$last:String!){ r: poolHourDatas(first:1000, orderBy:id, where:{pool_in:$ids, periodStartUnix_gte:$t, id_gt:$last}){ id pool{id} volumeUSD txCount } }',
    "v2": 'query($ids:[String!],$t:Int!,$last:String!){ r: pairHourDatas(first:1000, orderBy:id, where:{pair_in:$ids, hourStartUnix_gte:$t, id_gt:$last}){ id pair{id} hourlyVolumeUSD hourlyTxns } }',
}
UNI_CREATED = {
    "v3": 'query($ids:[String!]){ r: pools(first:1000, where:{id_in:$ids}){ id createdAtTimestamp createdAtBlockNumber } }',
    "v2": 'query($ids:[String!]){ r: pairs(first:1000, where:{id_in:$ids}){ id createdAtTimestamp createdAtBlockNumber } }',
}
UNI_COUNT = {"v3": 'c%d: swaps(first:%d, orderBy:timestamp, orderDirection:desc, where:{pool:"%s", timestamp_gte:"%d"}){ timestamp amountUSD }',
             "v2": 'c%d: swaps(first:%d, orderBy:timestamp, orderDirection:desc, where:{pair:"%s", timestamp_gte:"%d"}){ timestamp amountUSD }'}
PCS_SWAP = "0x19b47279256b2a23a1665c810c8d55a1758940ee09377d4f8d26497a3577dc83"


def stats_24h(conn, pools, max_pcs=12):
    """Fill swaps24 / vol24_usd / last_swap_ts / created_ts for candidate pools.
    Uniswap: subgraph (hour data for volume; exact swap count capped at 200; creation time).
    PancakeSwap v3: eth_getLogs over 24h (no subgraph in budget). Anything not measured stays None (UNRESOLVED)."""
    now = int(time.time())
    since = now - 86400
    for proto in ("v3", "v2"):
        ps = [p for p in pools if p["protocol"] == proto]
        ids = [p["pool"] for p in ps]
        if not ids:
            continue
        vol = defaultdict(float)
        for i in range(0, len(ids), 100):
            last = ""
            while True:
                rows = graph(proto, UNI_HOURS[proto], {"ids": ids[i:i + 100], "t": since - 3600, "last": last})["r"]
                for r in rows:
                    pid = (r.get("pool") or r.get("pair"))["id"]
                    vol[pid] += float(r.get("volumeUSD") or r.get("hourlyVolumeUSD") or 0)
                if len(rows) < 1000:
                    break
                last = rows[-1]["id"]
        created = {}
        for i in range(0, len(ids), 500):
            for r in graph(proto, UNI_CREATED[proto], {"ids": ids[i:i + 500]})["r"]:
                created[r["id"]] = (int(r["createdAtTimestamp"]), int(r["createdAtBlockNumber"]))
        for i in range(0, len(ps), 20):
            chunk = ps[i:i + 20]
            d = graph(proto, "{ %s }" % " ".join(UNI_COUNT[proto] % (j, 200, p["pool"], since) for j, p in enumerate(chunk)))
            for j, p in enumerate(chunk):
                sw = d[f"c{j}"]
                p["swaps24"] = len(sw)                      # exact up to 200 (gates need >= 40 / 20)
                p["swaps24_capped"] = len(sw) == 200
                p["last_swap_ts"] = int(sw[0]["timestamp"]) if sw else None
                p["vol24_usd"] = vol.get(p["pool"], 0.0)
                p["stats_source"] = "graph:" + proto
                if p["pool"] in created:
                    p["created_ts"], p["created_block"] = created[p["pool"]]
                    p["created_source"] = "graph:" + proto
    _v4_stats(conn, [p for p in pools if p["protocol"] == "v4"], now)
    pcs = sorted([p for p in pools if p["protocol"] == "pcs_v3" and p.get("liq_usd")], key=lambda p: -p["liq_usd"])[:max_pcs]
    if pcs:
        head = int(rpc("eth_blockNumber", [])[0], 16)
        lo = head - 7200
        by = {p["pool"]: p for p in pcs}
        for p in pcs:
            p.update(swaps24=0, vol24_usd=0.0, last_swap_ts=None, stats_source="rpc:getLogs")
        last_blk = {}
        logs, used = get_logs(list(by), [[PCS_SWAP]], lo, head, archive=True)
        for l in logs:
            p = by[l["address"].lower()]
            p["swaps24"] += 1
            d = l["data"]
            a0, a1 = word(d, 0), word(d, 1)
            a0 = a0 - (1 << 256) if a0 >= 1 << 255 else a0
            a1 = a1 - (1 << 256) if a1 >= 1 << 255 else a1
            aq = abs(a1 if p["token_is0"] else a0) / 10 ** p["quote_decimals"]
            qusd = quote_usd_now(conn, p["quote"])
            p["vol24_usd"] += aq * qusd if qusd else 0
            last_blk[p["pool"]] = max(last_blk.get(p["pool"], 0), int(l["blockNumber"], 16))
        for pid, b in last_blk.items():
            by[pid]["last_swap_ts"] = now - (head - b) * 12      # block-time estimate, labelled in stats_source
            by[pid]["stats_source"] = "rpc:getLogs(last_swap_ts~12s/block)"


def _v4_stats(conn, pools, now):
    """v4 24h swap count / volume from PoolManager Swap logs (topic1 = PoolId). Swap amounts are swapper deltas."""
    if not pools:
        return
    head = int(rpc("eth_blockNumber", [])[0], 16)
    by = {p["pool"]: p for p in pools}
    for p in pools:
        p.update(swaps24=0, vol24_usd=0.0, last_swap_ts=None, stats_source="rpc:getLogs:v4(last_swap_ts~12s/block)",
                 created_source="rpc:PoolManager.Initialize(block)")
    ids = list(by)
    last_blk = {}
    for i in range(0, len(ids), 20):
        logs, _ = get_logs([v4.POOL_MANAGER], [[v4.T_SWAP], ids[i:i + 20]], head - 7200, head, archive=True)
        for l in logs:
            p = by.get(l["topics"][1])
            if not p:
                continue
            p["swaps24"] += 1
            aq = abs(signed(word(l["data"], 0 if not p["token_is0"] else 1))) / 10 ** p["quote_decimals"]
            qusd = quote_usd_now(conn, p["quote"])
            p["vol24_usd"] += aq * qusd if qusd else 0
            last_blk[p["pool"]] = max(last_blk.get(p["pool"], 0), int(l["blockNumber"], 16))
    for pid, b in last_blk.items():
        by[pid]["last_swap_ts"] = now - (head - b) * 12


# ---------------- stablecoin behaviour ----------------
STABLE_BAND = (0.97, 1.03)     # every daily price in the last 30 days inside this band...
STABLE_MAX_VOL = 0.005         # ...and stdev of daily log returns <= 0.5% ("tiny volatility")
STABLE_MIN_DAYS = 25           # need >= 25 daily prices out of 30, else not judged (stays a normal candidate)
STABLE_TTL = 7 * 86400
STABLE_Q = {
    "v3": '%s: tokenDayDatas(first:40, orderBy:date, orderDirection:asc, where:{token:"%s", date_gte:%d}){ date priceUSD }',
    "v2": '%s: tokenDayDatas(first:40, orderBy:date, orderDirection:asc, where:{token:"%s", date_gte:%d}){ date priceUSD }',
}


def behaviour_stables(conn, tokens, pools_by_token):
    """{token: reason} for tokens whose 30-day daily USD price (Uniswap v3 token entity; v2 for v2-only tokens) stays
    inside STABLE_BAND with daily-return volatility <= STABLE_MAX_VOL. Each verdict is cached 7 days in kv."""
    now = int(time.time())
    since = now - now % 86400 - 30 * 86400
    out, need = {}, []
    for t in tokens:
        c = kv_get(conn, f"stable_check:{t}")
        if c and now - c["ts"] < STABLE_TTL:
            if c["stable"]:
                out[t] = c["why"]
        else:
            need.append(t)
    series = {}
    for proto in ("v3", "v2"):
        todo = [t for t in need if len(series.get(t, [])) < STABLE_MIN_DAYS
                and (proto == "v3" or any(p["protocol"] == "v2" for p in pools_by_token.get(t, [])))]
        for i in range(0, len(todo), 10):
            ch = todo[i:i + 10]
            d = graph(proto, "{ %s }" % " ".join(STABLE_Q[proto] % (f"t{j}", t, since) for j, t in enumerate(ch)))
            for j, t in enumerate(ch):
                pts = [float(r["priceUSD"]) for r in d.get(f"t{j}") or [] if float(r["priceUSD"]) > 0]
                if len(pts) > len(series.get(t, [])):
                    series[t] = pts
    for t in need:
        pts = series.get(t, [])
        res = {"ts": now, "stable": False, "days": len(pts)}
        if len(pts) >= STABLE_MIN_DAYS:
            rets = [math.log(b / a) for a, b in zip(pts, pts[1:])]
            vol = statistics.pstdev(rets) if len(rets) > 1 else 0.0
            lo, hi = min(pts), max(pts)
            res.update(min=lo, max=hi, vol=vol)
            if STABLE_BAND[0] <= lo and hi <= STABLE_BAND[1] and vol <= STABLE_MAX_VOL:
                res["stable"] = True
                res["why"] = (f"behaviour: 30d price ${lo:.4f}-${hi:.4f}, daily volatility {vol:.2%} "
                              f"({len(pts)} days, Uniswap subgraph)")
                out[t] = res["why"]
        kv_set(conn, f"stable_check:{t}", res, "graph:tokenDayData")
    if need:
        log.info("stable behaviour check: %d tokens checked, %d stable", len(need), sum(1 for t in need if t in out))
    return out


# ---------------- fresh pools (factory creation events) ----------------
def scan_fresh(conn):
    head = int(rpc("eth_blockNumber", [])[0], 16)
    start = kv_get(conn, "fresh_scan_block") or head - 1800          # first run: last ~6h
    start = max(start, head - 7200)
    ts = now_iso()
    n = 0
    logs, _ = get_logs([v["factory"] for v in VENUES.values()], [[T_PAIR_CREATED, T_POOL_CREATED]], start + 1, head,
                       archive=True)
    for l in logs:
        fac = l["address"].lower()
        venue = next(k for k, v in VENUES.items() if v["factory"] == fac)
        t0, t1 = addr_of(l["topics"][1]), addr_of(l["topics"][2])
        if l["topics"][0] == T_PAIR_CREATED:
            pool, fee = addr_of(l["data"][2:66]), None
        else:
            fee, pool = int(l["topics"][3], 16), addr_of(l["data"][66:130])
        conn.execute("INSERT OR IGNORE INTO fresh_pools VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                     (pool, venue, fac, t0, t1, fee, int(l["blockNumber"], 16), None, l["transactionHash"],
                      "rpc:getLogs:factory", ts))
        n += 1
    for r in conn.execute("SELECT * FROM v4_pools WHERE created_block > ? AND created_block <= ?", (start, head)).fetchall():
        conn.execute("INSERT OR IGNORE INTO fresh_pools VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                     (r["pool_id"], "uni_v4", v4.POOL_MANAGER, r["currency0"], r["currency1"], r["fee"], r["created_block"],
                      None, r["tx_hash"], "rpc:getLogs:PoolManager.Initialize", ts))
        n += 1
    kv_set(conn, "fresh_scan_block", head, "rpc")
    log.info("fresh scan: %d new pool-creation events up to block %d", n, head)


# ---------------- picker ----------------
def gmgn_scores(conn, run_id):
    sc = defaultdict(float)
    prov = defaultdict(list)
    for r in conn.execute("SELECT token, window, metric, rank FROM gmgn_obs WHERE run_id=?", (run_id,)):
        sc[r["token"]] += (gmgn.LIMIT + 1 - r["rank"]) / gmgn.LIMIT     # 1.0 for rank 1, ~0 for rank 100; max 12
        prov[r["token"]].append(f"{r['window']}/{r['metric']}#{r['rank']}")
    return sc, prov


def pick_authoritative(pools, current_pool=None):
    """Deepest pool with recent swaps and usable USD valuation. Sticky: switch only if 25% deeper."""
    usable = [p for p in pools if p.get("liq_usd") and p.get("price_usd") and (p.get("swaps24") or 0) > 0]
    if not usable:
        return None, sorted(pools, key=lambda p: -(p.get("liq_usd") or 0))
    # fail closed on v4 custom hooks: a hooked pool is authoritative only when no hook-free pool is usable
    plain = [p for p in usable if not p.get("custom_hook")]
    usable = plain or usable
    usable.sort(key=lambda p: -p["liq_usd"])
    best = usable[0]
    cur = next((p for p in usable if p["pool"] == current_pool), None)
    if cur and best["pool"] != cur["pool"] and best["liq_usd"] < cur["liq_usd"] * CFG["pool_switch_margin"]:
        best = cur
    return best, usable


def gate(p, sec, lane):
    """Return list of failure reasons ([] = pass). Missing evidence fails as UNRESOLVED, never passes.
    Transactions = Swap events in the last 24h, summed across the token's measured approved pools."""
    f = []
    if p is None:
        return ["no approved authoritative pool"]
    if not p.get("price_usd"):
        f.append("unusable price (UNRESOLVED)")
    liq, tx = p.get("liq_usd"), p.get("swaps24")
    if lane == "fresh":
        floor, need = CFG["fresh_liq"], CFG["fresh_txns"]
        age = (time.time() - p["created_ts"]) / 60 if p.get("created_ts") else None
        if age is None:
            f.append("pool age UNRESOLVED")
        elif age <= CFG["fresh_age_min"]:
            f.append(f"age {age:.0f}m<=20m")
    else:
        floor, need = CFG["normal_liq"], CFG["normal_txns"]
    if liq is None or liq < floor:
        f.append(f"liq<{floor / 1e3:.0f}k" if liq is not None else "liquidity UNRESOLVED")
    if tx is None or tx < need:
        f.append(f"txns24<{need}" if tx is not None else "txns UNRESOLVED")
    if sec and sec["status"] == "FAIL":
        f.append("security FAIL: " + (sec["fail_reasons"] or ""))
    return f


def _save_pools(conn, pools, ts):
    now = int(time.time())
    for p in pools:
        conn.execute("""INSERT OR REPLACE INTO venue_pools VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (p["pool"], p["venue"], p["factory"], p["fee"], p["token"], p["quote"], p["token_is0"],
                      p["token_decimals"], p["quote_decimals"], p.get("liq_usd"), p.get("price_usd"), p.get("price_quote"),
                      p.get("token_bal"), p.get("quote_bal"), p.get("created_ts"), p.get("created_block"),
                      p.get("created_source"), p.get("swaps24"), p.get("vol24_usd"), p.get("stats_source"),
                      p.get("last_swap_ts"), now, "rpc:factory+multicall", ts))


def ensure_epoch(conn, token, symbol, p, now, ts):
    open_ = conn.execute("SELECT * FROM pool_epochs WHERE token=? AND end_ts IS NULL", (token,)).fetchone()
    if open_ and open_["pool"] == p["pool"]:
        return open_["epoch_id"]
    if open_:
        conn.execute("UPDATE pool_epochs SET end_ts=?, end_reason='authoritative_pool_changed' WHERE epoch_id=?",
                     (now, open_["epoch_id"]))
    n = conn.execute("SELECT COUNT(*) FROM pool_epochs WHERE token=?", (token,)).fetchone()[0] + 1
    eid = f"eth:{token}:{n}"
    qsym = conn.execute("SELECT symbol FROM tokens WHERE address=?", (p["quote"],)).fetchone()
    conn.execute("""INSERT INTO pool_epochs(epoch_id,chain,token,symbol,pool,protocol,token_is0,quote_token,quote_symbol,
                    token_decimals,quote_decimals,start_ts,source,ts) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (eid, CHAIN, token, symbol, p["pool"], p["protocol"], p["token_is0"], p["quote"],
                  qsym[0] if qsym else None, p["token_decimals"], p["quote_decimals"], now, "pot:" + p["venue"], ts))
    return eid


def _event(conn, run_id, token, symbol, ev, reason, score, ts):
    conn.execute("INSERT INTO pot_events(run_id,token,symbol,event,reason,score,source,ts) VALUES(?,?,?,?,?,?,?,?)",
                 (run_id, token, symbol, ev, reason, score, "pot", ts))


def run(conn):
    ts, now = now_iso(), int(time.time())
    run_id = gmgn.run(conn)
    try:
        v4.index(conn, V4_QUOTES)
    except Exception as e:
        record_error(conn, "pot", "v4_index", e)       # v4 then uses the index as of the last successful run
    try:
        scan_fresh(conn)
    except Exception as e:
        record_error(conn, "pot", "fresh_scan", e)
    if run_id is None:
        record_error(conn, "pot", "gmgn", "no GMGN data this run; pot left unchanged")
        return
    scores, prov = gmgn_scores(conn, run_id)
    sym = {r["token"]: r["symbol"] for r in conn.execute("SELECT token, symbol FROM gmgn_obs WHERE run_id=?", (run_id,))}
    incumbents = {r["token"]: dict(r) for r in conn.execute("SELECT * FROM pot WHERE kind='pot' AND status IN ('active','untrusted')")}
    for t in MAJORS:
        sym.setdefault(t, None)
    candidates = []
    grouped = {}
    for t in set(sym) | set(incumbents):
        if t in MAJORS:
            continue
        g = peg_group(t, sym.get(t))
        if g:
            grouped[t] = g
            continue
        if is_stable(t, sym.get(t)):
            continue
        candidates.append(t)
    pools_by_token, meta = resolve_pools(conn, candidates + list(MAJORS))
    for t, m in meta.items():
        if not sym.get(t):
            sym[t] = m.get("symbol")
    # stablecoins: known list (address / symbol) + behaviour (30-day daily price within 0.97-1.03, tiny volatility)
    stables = {t: "known stablecoin list" for t in set(sym) | set(incumbents) if t not in MAJORS and is_stable(t, sym.get(t))}
    plausible = [t for t in candidates
                 if any((p.get("liq_usd") or 0) >= min(CFG["normal_liq"], CFG["fresh_liq"]) for p in pools_by_token.get(t, []))]
    try:
        for t, why in behaviour_stables(conn, plausible, pools_by_token).items():
            stables[t] = why
    except Exception as e:
        record_error(conn, "pot", "stable_behaviour", e)
    candidates = [t for t in candidates if t not in stables]
    kv_set(conn, "stables_excluded", {t: [sym.get(t), why] for t, why in stables.items()}, "pot")
    # keep only plausible pools for stats (cheap): per token, the 3 deepest
    stat_pools = []
    for t, ps in pools_by_token.items():
        stat_pools += sorted([p for p in ps if p.get("liq_usd")], key=lambda p: -p["liq_usd"])[:3]
    stats_24h(conn, stat_pools)
    _save_pools(conn, [p for ps in pools_by_token.values() for p in ps], ts)

    sec = {}     # filled below, only for tokens that matter (spec: enrich only new entrants / stale records)
    head_blk = int(rpc("eth_blockNumber", [])[0], 16)
    fresh_pools = {r["pool"]: dict(r) for r in conn.execute(
        "SELECT * FROM fresh_pools WHERE created_block >= ?", (head_blk - CFG["fresh_window_h"] * 300,))}
    results = {}
    for t in candidates:
        cur = conn.execute("SELECT pool FROM pool_epochs WHERE token=? AND end_ts IS NULL", (t,)).fetchone()
        best, usable = pick_authoritative(pools_by_token.get(t, []), cur[0] if cur else None)
        if best:
            # liquidity = authoritative pool only; 24h swaps/volume = summed over the token's measured approved pools
            measured = [p for p in pools_by_token.get(t, []) if p.get("swaps24") is not None]
            best = dict(best, pool_swaps24=best.get("swaps24"), pool_vol24_usd=best.get("vol24_usd"),
                        swaps24=sum(p["swaps24"] for p in measured) if measured else None,     # nothing measured -> UNRESOLVED
                        vol24_usd=sum(p.get("vol24_usd") or 0 for p in measured) if measured else None)
        lane = "normal"
        if best and best["pool"] in fresh_pools:
            fp = fresh_pools[best["pool"]]
            if fp["created_ts"] is None:     # exact creation time from the block header (only for pools that matter)
                blk, _ = rpc("eth_getBlockByNumber", [hex(fp["created_block"]), False], archive=True)
                fp["created_ts"] = int(blk["timestamp"], 16)
                conn.execute("UPDATE fresh_pools SET created_ts=? WHERE pool=?", (fp["created_ts"], best["pool"]))
            best["created_ts"], best["created_block"] = fp["created_ts"], fp["created_block"]
            best["created_source"] = "rpc:factory_event"
            older_liquid = [p for p in usable if p["pool"] != best["pool"] and (p.get("liq_usd") or 0) >= CFG["fresh_liq"]
                            and p["pool"] not in fresh_pools]
            if not older_liquid and t in scores:       # first credible liquid market + in current GMGN set
                lane = "fresh"
        fails = gate(best, sec.get(t), lane)
        if t not in scores and t not in incumbents:
            fails.append("not in current GMGN set")
        results[t] = dict(token=t, pool=best, lane=lane, fails=fails, score=scores.get(t, 0.0))

    # security: only tokens that pass every non-security gate, plus incumbents (keeps GoPlus well under 100 req/day)
    need = [t for t, r in results.items() if not r["fails"] or t in incumbents]
    sec = security.ensure(conn, need)
    for t in need:
        r = results[t]
        r["fails"] = gate(r["pool"], sec.get(t), r["lane"]) + [f for f in r["fails"] if f == "not in current GMGN set"]

    conn.execute("BEGIN")
    for r in results.values():
        p = r["pool"]
        conn.execute("INSERT OR REPLACE INTO picker_results VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (run_id, r["token"], sym.get(r["token"]), r["lane"],
                      int(not r["fails"]), "; ".join(r["fails"]), r["score"], p["pool"] if p else None,
                      p["venue"] if p else None, p.get("liq_usd") if p else None, p.get("swaps24") if p else None,
                      p.get("vol24_usd") if p else None, (sec.get(r["token"]) or {}).get("status", "UNRESOLVED"),
                      "pot:picker", ts))
    conn.execute("COMMIT")

    # ---------------- rotation ----------------
    conn.execute("BEGIN")
    resid = CFG["residence_h"] * 3600
    active = {}
    for t, inc in incumbents.items():
        r = results.get(t)
        p = r["pool"] if r else None
        s = sec.get(t)
        reason = None
        if t in stables:                                           # stablecoins never sit in the pot
            conn.execute("UPDATE pot SET status='removed', remove_reason=?, removed_ts=?, ts=? WHERE token=?",
                         ("stablecoin: " + stables[t], now, ts, t))      # slot goes back to the Picker below
            _event(conn, run_id, t, inc["symbol"], "removed", "stablecoin: " + stables[t], inc["score"], ts)
            continue
        # immediate removals (ignore residence)
        if s and s["status"] == "FAIL" and any(k in (s["fail_reasons"] or "") for k in ("honeypot", "cannot_sell", "sell_tax")):
            reason = "security: " + s["fail_reasons"]
        elif p is None:
            reason = "invalid pool: no approved authoritative pool"
        elif not p.get("price_usd"):
            reason = "unusable price"
        else:
            entry_liq = kv_get(conn, f"entry_liq:{t}")
            if entry_liq and p["liq_usd"] < entry_liq * CFG["collapse_frac"]:
                reason = f"liquidity collapse ({p['liq_usd']:,.0f} < 25% of entry {entry_liq:,.0f})"
        if reason:
            if inc["status"] == "active":
                conn.execute("UPDATE pot SET status='untrusted', remove_reason=?, removed_ts=?, ts=? WHERE token=?",
                             (reason, now, ts, t))
                _event(conn, run_id, t, inc["symbol"], "untrusted", reason, inc["score"], ts)
            elif now - (inc["removed_ts"] or now) > 2 * 3600:     # keep untrusted ~2h for diagnosis, then drop
                conn.execute("UPDATE pot SET status='removed', ts=? WHERE token=?", (ts, t))
                _event(conn, run_id, t, inc["symbol"], "removed", inc["remove_reason"], inc["score"], ts)
            continue
        if inc["status"] == "untrusted":                           # recovered
            conn.execute("UPDATE pot SET status='active', remove_reason=NULL, removed_ts=NULL WHERE token=?", (t,))
            _event(conn, run_id, t, inc["symbol"], "restored", "checks pass again", r["score"], ts)
        absent = 0 if t in scores else (inc["absent_runs"] or 0) + 1
        floor = CFG["fresh_liq"] if inc["lane"] == "fresh" else CFG["normal_liq"]
        liq_fail = (inc["liq_fail_runs"] or 0) + 1 if p["liq_usd"] < floor else 0
        quiet = conn.execute("""SELECT COUNT(*) FROM swaps s JOIN pool_epochs e USING(epoch_id)
                                WHERE e.token=? AND s.block_ts >= ? AND s.usd_value >= ?""",
                             (t, now - CFG["quiet_hours_out"] * 3600, CFG["meaningful_swap_usd"])).fetchone()[0] == 0
        tracked_long = now - inc["entered_ts"] >= CFG["quiet_hours_out"] * 3600
        normal_reason = None
        if absent >= CFG["absent_runs_out"]:
            normal_reason = "absent from all GMGN rankings 3 runs"
        elif quiet and tracked_long:
            normal_reason = "no meaningful swaps for 6h"
        elif liq_fail >= CFG["liq_fail_runs_out"]:
            normal_reason = "two consecutive liquidity failures"
        if normal_reason and now - inc["entered_ts"] >= resid:
            conn.execute("UPDATE pot SET status='removed', removed_ts=?, remove_reason=?, ts=? WHERE token=?",
                         (now, normal_reason, ts, t))
            _event(conn, run_id, t, inc["symbol"], "removed", normal_reason, r["score"], ts)
            continue
        epoch = ensure_epoch(conn, t, sym.get(t) or inc["symbol"], p, now, ts)
        conn.execute("""UPDATE pot SET score=?, absent_runs=?, liq_fail_runs=?, last_run_id=?, epoch_id=?, ts=? WHERE token=?""",
                     (r["score"], absent, liq_fail, run_id, epoch, ts, t))
        active[t] = r["score"]

    entrants = sorted([r for r in results.values() if not r["fails"] and r["token"] not in active
                       and r["token"] not in incumbents], key=lambda r: -r["score"])
    for r in entrants:
        t = r["token"]
        if len(active) >= CFG["hard_max"]:
            break
        if len(active) >= CFG["target"]:
            removable = [(s, tok) for tok, s in active.items()
                         if now - (incumbents.get(tok, {}).get("entered_ts") or now) >= resid]
            if not removable:
                break
            weakest_s, weakest = min(removable)
            if r["score"] <= weakest_s * CFG["entry_margin"] + CFG["entry_add"]:
                break                                          # hysteresis: not clearly better
            conn.execute("UPDATE pot SET status='removed', removed_ts=?, remove_reason=?, ts=? WHERE token=?",
                         (now, f"displaced by {sym.get(t)} (score {r['score']:.2f} vs {weakest_s:.2f})", ts, weakest))
            _event(conn, run_id, weakest, sym.get(weakest), "displaced", sym.get(t), weakest_s, ts)
            del active[weakest]
        p = r["pool"]
        epoch = ensure_epoch(conn, t, sym.get(t), p, now, ts)
        conn.execute("""INSERT OR REPLACE INTO pot(token,symbol,lane,kind,group_name,status,entered_ts,score,absent_runs,
                        liq_fail_runs,last_run_id,epoch_id,source,ts) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (t, sym.get(t), r["lane"], "pot", None, "active", now, r["score"], 0, 0, run_id, epoch,
                      "gmgn+factory+goplus", ts))
        kv_set(conn, f"entry_liq:{t}", p["liq_usd"], "pot")
        _event(conn, run_id, t, sym.get(t), "entered", f"{r['lane']} lane; " + ", ".join(prov.get(t, [])[:4]), r["score"], ts)
        active[t] = r["score"]

    # majors: always tracked, outside the pot count
    for t, g in MAJORS.items():
        best, _ = pick_authoritative(pools_by_token.get(t, []),
                                     (conn.execute("SELECT pool FROM pool_epochs WHERE token=? AND end_ts IS NULL", (t,)).fetchone() or [None])[0])
        if not best:
            record_error(conn, "pot", "major", f"{g} {t}: no authoritative pool")
            continue
        epoch = ensure_epoch(conn, t, sym.get(t), best, now, ts)
        conn.execute("""INSERT OR REPLACE INTO pot(token,symbol,lane,kind,group_name,status,entered_ts,score,epoch_id,source,ts)
                        VALUES(?,?,?,?,?,?,COALESCE((SELECT entered_ts FROM pot WHERE token=?),?),?,?,?,?)""",
                     (t, sym.get(t), "benchmark", "major", g, "active", t, now, None, epoch, "major", ts))
    # pegged copies: grouped, recorded, never tracked as pot entries
    kv_set(conn, "pegged_grouped", {t: [g, sym.get(t)] for t, g in grouped.items()}, "pot")
    # close epochs of anything no longer tracked (incl. the step-1 top-20 universe)
    tracked = {r[0] for r in conn.execute("SELECT epoch_id FROM pot WHERE status IN ('active','untrusted') AND epoch_id IS NOT NULL")}
    for r in conn.execute("SELECT epoch_id FROM pool_epochs WHERE end_ts IS NULL").fetchall():
        if r[0] not in tracked:
            conn.execute("UPDATE pool_epochs SET end_ts=?, end_reason='not_in_pot' WHERE epoch_id=?", (now, r[0]))
    conn.execute("COMMIT")
    n_act = conn.execute("SELECT COUNT(*) FROM pot WHERE kind='pot' AND status='active'").fetchone()[0]
    log.info("pot run %d: %d candidates, %d pass picker, pot=%d active", run_id, len(results),
             sum(1 for r in results.values() if not r["fails"]), n_act)


def safe_run(conn):
    try:
        run(conn)
    except Exception as e:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        record_error(conn, "pot", "run", repr(e))
        raise
