"""DISCOVERY (hourly): pick pools (>=100 swaps/24h, >=$100k TVL, not stable/stable, quoted in WETH/WBTC/stable),
rank tokens by 24h volume, keep top 20, pin each token's authoritative pool (highest TVL) under a pool epoch."""
import logging, time
from collections import defaultdict
from common import (CHAIN, QUOTE_RANK, STABLES, graph, is_stable, now_iso, record_error, SourceError)

log = logging.getLogger("discovery")
MIN_SWAPS, MIN_TVL, TOP_N = 100, 100_000, 20
MAX_SANE_TVL = 20_000_000_000      # spam pools report absurd TVL (e.g. $1e12); reject above this
HOUR_VOL_FLOOR = 500               # ignore pool-hours with < $500 volume (keeps paging cheap)

HOURS_Q = {
    "v3": """query($t:Int!,$last:String!){ rows: poolHourDatas(first:1000, orderBy:id, orderDirection:asc,
            where:{periodStartUnix_gte:$t, volumeUSD_gt:%d, id_gt:$last}){ id pool{id} volumeUSD txCount } }""" % HOUR_VOL_FLOOR,
    "v2": """query($t:Int!,$last:String!){ rows: pairHourDatas(first:1000, orderBy:id, orderDirection:asc,
            where:{hourStartUnix_gte:$t, hourlyVolumeUSD_gt:%d, id_gt:$last}){ id pair{id} hourlyVolumeUSD hourlyTxns } }""" % HOUR_VOL_FLOOR,
}
TOK = "{ id symbol name decimals }"
POOLS_Q = {
    "v3": "query($ids:[String!]){ rows: pools(first:1000, where:{id_in:$ids}){ id feeTier totalValueLockedUSD token0%s token1%s } }" % (TOK, TOK),
    "v2": "query($ids:[String!]){ rows: pairs(first:1000, where:{id_in:$ids}){ id reserveUSD token0%s token1%s } }" % (TOK, TOK),
}
SWAPCOUNT_Q = {  # aliased: one query checks up to 25 pools
    "v3": 'c%d: swaps(first:%d, where:{pool:"%s", timestamp_gte:"%d"}){ id }',
    "v2": 'c%d: swaps(first:%d, where:{pair:"%s", timestamp_gte:"%d"}){ id }',
}


def _hour_rows(proto, since):
    out, last = [], ""
    while True:
        rows = graph(proto, HOURS_Q[proto], {"t": since, "last": last})["rows"]
        out += rows
        if len(rows) < 1000:
            return out
        last = rows[-1]["id"]


def _pool_details(proto, ids):
    det = {}
    for i in range(0, len(ids), 500):
        for r in graph(proto, POOLS_Q[proto], {"ids": ids[i:i + 500]})["rows"]:
            det[r["id"]] = r
    return det


def _pick_sides(t0, t1):
    """Return (token, quote) dicts, or None if neither side is a recognised quote asset."""
    r0, r1 = QUOTE_RANK.get(t0["id"]), QUOTE_RANK.get(t1["id"])
    if r0 is None and r1 is None:
        return None
    if r1 is not None and (r0 is None or r1 < r0):
        return t0, t1
    if r0 is not None and (r1 is None or r0 < r1):
        return t1, t0
    return None  # same rank (e.g. two stables) -> no tradeable token


def run(conn):
    now = int(time.time())
    since = now - 86400
    ts = now_iso()
    cur = conn.execute("INSERT INTO discovery_runs(ts,source,window_start,window_end,status) VALUES(?,?,?,?,?)",
                       (ts, "graph:uniswap-v2+v3", since, now, "running"))
    run_id = cur.lastrowid
    cands, hour_total = [], 0
    for proto in ("v3", "v2"):
        rows = _hour_rows(proto, since)
        hour_total += len(rows)
        agg = defaultdict(lambda: [0.0, 0])
        for r in rows:
            pid = (r.get("pool") or r.get("pair"))["id"]
            agg[pid][0] += float(r.get("volumeUSD") or r.get("hourlyVolumeUSD") or 0)
            agg[pid][1] += int(r.get("txCount") or r.get("hourlyTxns") or 0)
        busy = [p for p, (v, n) in agg.items() if n >= MIN_SWAPS]   # txCount is a superset of swaps: verified below
        det = _pool_details(proto, busy)
        log.info("%s: %d hour rows, %d pools, %d with >=%d tx", proto, len(rows), len(agg), len(busy), MIN_SWAPS)
        for pid in busy:
            d = det.get(pid)
            if not d:
                continue
            t0, t1 = d["token0"], d["token1"]
            tvl = float(d.get("totalValueLockedUSD") or d.get("reserveUSD") or 0)
            reason = None
            if is_stable(t0["id"], t0["symbol"]) and is_stable(t1["id"], t1["symbol"]):
                reason = "stable/stable"
            elif tvl < MIN_TVL:
                reason = "tvl<100k"
            elif tvl > MAX_SANE_TVL:
                reason = "tvl_insane"
            elif _pick_sides(t0, t1) is None:
                reason = "no_quote_asset"
            cands.append(dict(proto=proto, pool=pid, d=d, tvl=tvl, vol=agg[pid][0], tx=agg[pid][1], reason=reason))

    # Exact check (swaps only, not mints/burns) for pools that passed the cheap filters.
    for proto in ("v3", "v2"):
        todo = [c for c in cands if not c["reason"] and c["proto"] == proto]
        for i in range(0, len(todo), 25):
            chunk = todo[i:i + 25]
            res = graph(proto, "{ %s }" % " ".join(SWAPCOUNT_Q[proto] % (j, MIN_SWAPS, c["pool"], since)
                                                     for j, c in enumerate(chunk)))
            for j, c in enumerate(chunk):
                c["swaps_ok"] = len(res[f"c{j}"]) >= MIN_SWAPS
                if not c["swaps_ok"]:
                    c["reason"] = f"swaps24<{MIN_SWAPS}"

    tok_vol = defaultdict(float)
    tok_pools = defaultdict(list)
    for c in cands:
        d = c["d"]
        for t in (d["token0"], d["token1"]):
            conn.execute("INSERT OR REPLACE INTO tokens(address,symbol,name,decimals,source,ts) VALUES(?,?,?,?,?,?)",
                         (t["id"], t["symbol"], t["name"], int(t["decimals"]), "graph:" + c["proto"], ts))
        conn.execute("""INSERT OR REPLACE INTO pool_candidates(run_id,protocol,pool,token0,token1,sym0,sym1,fee_tier,tvl_usd,
                        vol24_usd,tx24,swaps24_ge100,eligible,reject_reason,source,ts) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (run_id, c["proto"], c["pool"], d["token0"]["id"], d["token1"]["id"], d["token0"]["symbol"],
                      d["token1"]["symbol"], int(d.get("feeTier") or 3000) if c["proto"] == "v3" else 3000, c["tvl"],
                      c["vol"], c["tx"], int(bool(c.get("swaps_ok"))), int(c["reason"] is None), c["reason"],
                      "graph:" + c["proto"], ts))
        if c["reason"] is None:
            tok, quote = _pick_sides(d["token0"], d["token1"])
            tok_vol[tok["id"]] += c["vol"]
            tok_pools[tok["id"]].append((c, tok, quote))

    ranked = sorted(tok_vol, key=lambda a: -tok_vol[a])[:TOP_N]
    keep = set()
    for rank, addr in enumerate(ranked, 1):
        c, tok, quote = max(tok_pools[addr], key=lambda x: x[0]["tvl"])   # authoritative = highest liquidity
        epoch = _ensure_epoch(conn, c, tok, quote, now, ts)
        keep.add(epoch)
        conn.execute("""INSERT INTO top_tokens(run_id,rank,token,symbol,vol24_usd,pool_count,pool,protocol,pool_tvl_usd,
                        quote_token,quote_symbol,epoch_id,source,ts) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (run_id, rank, addr, tok["symbol"], tok_vol[addr], len(tok_pools[addr]), c["pool"], c["proto"],
                      c["tvl"], quote["id"], quote["symbol"], epoch, "graph:" + c["proto"], ts))
    # Tokens that fell out of the top 20 -> close their epoch (tracking stops; history stays).
    for r in conn.execute("SELECT epoch_id FROM pool_epochs WHERE end_ts IS NULL").fetchall():
        if r["epoch_id"] not in keep:
            conn.execute("UPDATE pool_epochs SET end_ts=?, end_reason='dropped_from_top20' WHERE epoch_id=?", (now, r["epoch_id"]))
    elig = sum(1 for c in cands if c["reason"] is None)
    conn.execute("UPDATE discovery_runs SET hour_rows=?, candidates=?, eligible=?, status='ok' WHERE id=?",
                 (hour_total, len(cands), elig, run_id))
    log.info("run %d: %d candidates, %d eligible, top %d tokens", run_id, len(cands), elig, len(ranked))
    return run_id


def _ensure_epoch(conn, c, tok, quote, now, ts):
    open_ = conn.execute("SELECT * FROM pool_epochs WHERE token=? AND end_ts IS NULL", (tok["id"],)).fetchone()
    if open_ and open_["pool"] == c["pool"]:
        return open_["epoch_id"]
    if open_:
        conn.execute("UPDATE pool_epochs SET end_ts=?, end_reason='authoritative_pool_changed' WHERE epoch_id=?",
                     (now, open_["epoch_id"]))
    n = conn.execute("SELECT COUNT(*) FROM pool_epochs WHERE token=?", (tok["id"],)).fetchone()[0] + 1
    eid = f"eth:{tok['id']}:{n}"
    conn.execute("""INSERT INTO pool_epochs(epoch_id,chain,token,symbol,pool,protocol,token_is0,quote_token,quote_symbol,
                    token_decimals,quote_decimals,start_ts,source,ts) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (eid, CHAIN, tok["id"], tok["symbol"], c["pool"], c["proto"], int(c["d"]["token0"]["id"] == tok["id"]),
                  quote["id"], quote["symbol"], int(tok["decimals"]), int(quote["decimals"]), now,
                  "graph:" + c["proto"], ts))
    log.info("new epoch %s (%s on %s %s)", eid, tok["symbol"], c["proto"], c["pool"])
    return eid


def safe_run(conn):
    try:
        return run(conn)
    except (SourceError, Exception) as e:
        conn.execute("UPDATE discovery_runs SET status='failed', notes=? WHERE status='running'", (str(e)[:500],))
        record_error(conn, "discovery", "graph", e)
        return None
