"""READ POOLS: the token's other active pools, merged into the readings' trade stream.

The main (authoritative, deepest verified) pool stays the only pool for liquidity, sizing, trust and the action.
Readings (Continuation, Fade, Extension, Exhaustion, Pace/Ignition, Buy Juice) read swaps from the main pool PLUS every
other approved pool of the token that had >= 5% of the token's 24h volume. Candidates come from venue_pools, which the
hourly pot run fills from what we already index (factory PoolCreated/getPool lookups for v2/v3/PancakeSwap, the v4
Initialize index) with on-chain/subgraph 24h stats, so discovery costs no extra RPC calls.
Fail closed: a v4 pool with a custom hook or an unverified PoolId is never read (hook code could fake trades), and an
extra pool is only read once its 2h backfill has caught up with no open gap."""
import logging, time
from chain import PROTO_OF
from common import now_iso
import v4

log = logging.getLogger("readpools")
MIN_SHARE = 0.05            # spec: a pool's swaps are added only with >= 5% of the token's 24h volume
STATS_MAX_AGE = 3 * 3600    # venue_pools stats older than this are not trusted to add or drop pools
READY_LAG = 900             # an extra pool is read once its swap cursor is within 15 min of now (backfill done)


def _venue_rows(conn, token, now):
    return conn.execute("""SELECT v.*, p4.hooks, p4.id_ok FROM venue_pools v LEFT JOIN v4_pools p4 ON p4.pool_id = v.pool
                           WHERE v.token=? AND v.checked_ts >= ?""", (token, now - STATS_MAX_AGE)).fetchall()


def _eligible(r):
    if not (r["swaps24"] or 0) > 0:
        return False, "no swap in 24h"
    if r["venue"] == "uni_v4" and (not r["id_ok"] or v4.is_hooked(r["hooks"])):
        return False, "custom hook" if v4.is_hooked(r["hooks"]) else "PoolId not verified"
    if r["token_decimals"] is None or r["quote_decimals"] is None:
        return False, "decimals unknown"
    return True, None


def sync(conn, now=None):
    """Open/close read_pools rows to match the current pot. Pure DB work (no RPC)."""
    now = now or int(time.time())
    ts = now_iso()
    mains = {r["epoch_id"]: r for r in conn.execute(
        """SELECT e.* FROM pool_epochs e JOIN pot p ON p.epoch_id = e.epoch_id
           WHERE e.end_ts IS NULL AND p.status IN ('active','untrusted')""")}
    main_pools = {m["pool"] for m in mains.values()}
    open_ = {r["epoch_id"]: r for r in conn.execute("SELECT * FROM read_pools WHERE end_ts IS NULL")}
    added = closed = 0
    for eid, r in open_.items():
        if r["main_epoch_id"] not in mains or r["pool"] in main_pools:
            conn.execute("UPDATE read_pools SET end_ts=?, end_reason=? WHERE epoch_id=?",
                         (now, "main epoch closed" if r["main_epoch_id"] not in mains else "became a main pool", eid))
            closed += 1
    open_by_main = {}
    for r in conn.execute("SELECT * FROM read_pools WHERE end_ts IS NULL"):
        open_by_main.setdefault(r["main_epoch_id"], {})[r["pool"]] = r
    for meid, m in mains.items():
        rows = _venue_rows(conn, m["token"], now)
        if not rows:
            continue                                 # stale stats: keep what is open
        tot = sum(r["vol24_usd"] or 0 for r in rows if (r["swaps24"] or 0) > 0)
        want = {}
        for r in rows:
            if r["pool"] == m["pool"] or r["pool"] in main_pools or tot <= 0:
                continue
            share = (r["vol24_usd"] or 0) / tot
            ok, _ = _eligible(r)
            if ok and share >= MIN_SHARE:
                want[r["pool"]] = (r, share)
        cur = open_by_main.get(meid, {})
        for pool, row in cur.items():
            if pool not in want:
                conn.execute("UPDATE read_pools SET end_ts=?, end_reason=? WHERE epoch_id=?",
                             (now, "below 5% of 24h volume or inactive", row["epoch_id"]))
                closed += 1
            else:
                conn.execute("UPDATE read_pools SET share24=?, vol24_usd=?, ts=? WHERE epoch_id=?",
                             (want[pool][1], want[pool][0]["vol24_usd"], ts, row["epoch_id"]))
        for pool, (r, share) in want.items():
            if pool in cur:
                continue
            conn.execute("""INSERT INTO read_pools(epoch_id,token,symbol,pool,protocol,venue,token_is0,quote_token,token_decimals,
                            quote_decimals,main_epoch_id,share24,vol24_usd,start_ts,source,ts) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (f"read:{pool}:{now}", m["token"], m["symbol"], pool, PROTO_OF[r["venue"]], r["venue"], r["token_is0"],
                          r["quote"], r["token_decimals"], r["quote_decimals"], meid, share, r["vol24_usd"], now,
                          "venue_pools(" + (r["stats_source"] or "?") + ")", ts))
            added += 1
    if added or closed:
        log.info("read pools: +%d / -%d (now %d open)", added, closed,
                 conn.execute("SELECT COUNT(*) FROM read_pools WHERE end_ts IS NULL").fetchone()[0])
    return added, closed


def tracking_eps(conn):
    """Open extra pools as epoch-like dicts for tracking (swap stream only)."""
    return [dict(r, aux=True) for r in conn.execute("SELECT * FROM read_pools WHERE end_ts IS NULL")]


def for_main(conn, main_ep, now):
    """(ready_pools, pools_read) for one main epoch. ready_pools feed readings; pools_read is the output list."""
    rows = _venue_rows(conn, main_ep["token"], now)
    tot = sum(r["vol24_usd"] or 0 for r in rows if (r["swaps24"] or 0) > 0)
    mv = next((r["vol24_usd"] for r in rows if r["pool"] == main_ep["pool"]), None)
    listed = [{"pool": main_ep["pool"], "venue": main_ep["protocol"], "role": "main",
               "share_24h_volume": round(mv / tot, 4) if (mv is not None and tot > 0) else None,
               "vol24_usd": mv, "status": "read"}]
    ready = []
    for r in conn.execute("SELECT * FROM read_pools WHERE main_epoch_id=? AND end_ts IS NULL", (main_ep["epoch_id"],)):
        c = conn.execute("SELECT block_ts FROM cursors WHERE stream=?", ("swap:" + r["epoch_id"],)).fetchone()
        gap = conn.execute("SELECT 1 FROM gaps WHERE stream=? AND resolved_ts IS NULL", ("swap:" + r["epoch_id"],)).fetchone()
        if gap:
            st = "not read: open ingestion gap"
        elif not c or (c["block_ts"] or 0) < now - READY_LAG:
            st = "not read yet: 2h backfill in progress"
        else:
            st = "read"
            ready.append(dict(r))
        listed.append({"pool": r["pool"], "venue": r["protocol"], "role": "extra",
                       "share_24h_volume": round(r["share24"], 4) if r["share24"] is not None else None,
                       "vol24_usd": r["vol24_usd"], "status": st})
    return ready, listed
