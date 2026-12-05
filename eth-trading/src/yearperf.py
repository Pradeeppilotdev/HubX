"""YEAR PERFORMANCE: tokenDayData for the last 365 days per tracked token; 7d/30d/90d/1y/YTD returns.
PancakeSwap- and Uniswap v4-pool tokens use the Uniswap v3 token entity (token-level daily price)."""
import logging, time
from datetime import datetime, timezone
from common import graph, now_iso, record_error

log = logging.getLogger("yearperf")
Q = {
    "v3": "%s: tokenDayDatas(first:400, orderBy:date, orderDirection:asc, where:{token:\"%s\", date_gte:%d}){ date priceUSD volumeUSD totalValueLockedUSD }",
    "v2": "%s: tokenDayDatas(first:400, orderBy:date, orderDirection:asc, where:{token:\"%s\", date_gte:%d}){ date priceUSD dailyVolumeUSD totalLiquidityUSD }",
}


def _price_at(series, day):
    """Last price on or before `day` (unix midnight). series: sorted [(date, price)]."""
    best = None
    for d, p in series:
        if d <= day and p > 0:
            best = p
        elif d > day:
            break
    return best


def run(conn):
    now = int(time.time())
    today = now - now % 86400
    since = today - 366 * 86400
    ytd_base = int(datetime(datetime.now(timezone.utc).year, 1, 1, tzinfo=timezone.utc).timestamp()) - 86400
    eps = [dict(r) for r in conn.execute("SELECT * FROM pool_epochs WHERE end_ts IS NULL")]
    ts = now_iso()
    for proto in ("v3", "v2"):     # PancakeSwap-pool tokens use the Uniswap v3 token entity (token-level daily price)
        group = [e for e in eps if (e["protocol"] if e["protocol"] == "v2" else "v3") == proto]
        for i in range(0, len(group), 5):
            chunk = group[i:i + 5]
            try:
                data = graph(proto, "{ %s }" % " ".join(Q[proto] % (f"t{j}", e["token"], since) for j, e in enumerate(chunk)))
            except Exception as e:
                record_error(conn, "yearperf", "graph:" + proto, e)
                continue
            for j, ep in enumerate(chunk):
                rows = data[f"t{j}"]
                conn.execute("BEGIN")
                for r in rows:
                    conn.execute("INSERT OR REPLACE INTO token_day VALUES(?,?,?,?,?,?,?,?)",
                                 (ep["token"], int(r["date"]), proto, float(r["priceUSD"]),
                                  float(r.get("volumeUSD") or r.get("dailyVolumeUSD") or 0),
                                  float(r.get("totalValueLockedUSD") or r.get("totalLiquidityUSD") or 0),
                                  "graph:" + proto, ts))
                series = [(int(r["date"]), float(r["priceUSD"])) for r in rows]
                p_now = _price_at(series, today)
                ret = lambda base: (p_now / base - 1) if (p_now and base) else None
                first = series[0][0] if series else None
                conn.execute("INSERT OR REPLACE INTO token_perf VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (ep["token"], datetime.fromtimestamp(today, timezone.utc).date().isoformat(), ep["symbol"],
                              proto, p_now,
                              ret(_price_at(series, today - 7 * 86400)),
                              ret(_price_at(series, today - 30 * 86400)),
                              ret(_price_at(series, today - 90 * 86400)),
                              ret(_price_at(series, today - 365 * 86400)) if first and first <= today - 365 * 86400 else None,
                              ret(_price_at(series, ytd_base)) if first and first <= ytd_base else None,
                              len(series), "graph:" + proto, ts))
                conn.execute("COMMIT")
    log.info("year performance updated for %d tokens", len(eps))
