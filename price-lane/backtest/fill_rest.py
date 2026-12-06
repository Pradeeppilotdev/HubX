#!/usr/bin/env python3
"""BACKTEST: fill holes in the Binance download from public REST (full kline/funding history), into data/bn.sqlite only.
- perp + spot 1h klines from 2025-08-01 (warm-up for the 30-90 day z windows before the download starts on 2025-12-05)
  and any missing hours later (the download has no spot klines for 2026-11-02 .. 2026-12-04);
- Binance funding settlements from 2025-08-01.
Metrics (OI, long/short ratios) cannot be filled: Binance REST keeps only 30 days of them.
Existing rows are never overwritten (INSERT OR IGNORE)."""
import json, os, sqlite3, sys, time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from bnfeed import Rest, FAPI, SAPI

HOUR, DAY = 3_600_000, 86_400_000
START = int(datetime(2025, 8, 1, tzinfo=timezone.utc).timestamp() * 1000)


def log(*a):
    print(datetime.now(timezone.utc).strftime("%H:%M:%S"), *a, flush=True)


def missing_ranges(have, lo, hi):
    """Hour-aligned [a, b) ranges in [lo, hi) not covered by `have` (sorted bar-open times)."""
    hs, out, t = set(have), [], lo
    while t < hi:
        if t not in hs:
            a = t
            while t < hi and t not in hs:
                t += HOUR
            out.append((a, t))
        else:
            t += HOUR
    return out


def main():
    man = json.load(open(os.path.join(HERE, "binance", "manifest.json")))
    c = sqlite3.connect(os.path.join(HERE, "data", "bn.sqlite"))
    rest = Rest(0.2)
    now = int(time.time() * 1000)
    end = now - now % HOUR - HOUR  # last closed bar open
    added = {"bn_k1h": 0, "bn_s1h": 0, "bn_funding": 0}
    jobs = [("bn_k1h", FAPI + "/fapi/v1/klines", man["symbol_map"]), ("bn_s1h", SAPI + "/api/v3/klines", man["spot_symbol_map"])]
    for tbl, url, smap in jobs:
        for i, (coin, sym) in enumerate(sorted(smap.items())):
            have = [r[0] for r in c.execute(f"SELECT ts FROM {tbl} WHERE coin=? ORDER BY ts", (coin,))]
            for a, b in missing_ranges(have, START, end + HOUR):
                st = a
                while st < b:
                    rows = rest.get(url, {"symbol": sym, "interval": "1h", "startTime": st, "endTime": b - 1, "limit": 1000}) or []
                    rows = [r for r in rows if int(r[0]) + HOUR <= now]
                    cur = c.executemany(f"INSERT OR IGNORE INTO {tbl} VALUES(?,?,?,?,?,?,?,?,?,?)",
                                        [(coin, int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]),
                                          float(r[9]), float(r[7]), float(r[10])) for r in rows])
                    added[tbl] += cur.rowcount
                    if len(rows) < 1000:
                        break
                    st = int(rows[-1][0]) + HOUR
            c.commit()
            if i % 25 == 0:
                log(f"{tbl} {i + 1}/{len(smap)} {added}")
    for i, (coin, sym) in enumerate(sorted(man["symbol_map"].items())):
        first = c.execute("SELECT MIN(ts) FROM bn_funding WHERE coin=?", (coin,)).fetchone()[0] or now
        st = START
        while st < first:
            rows = rest.get(FAPI + "/fapi/v1/fundingRate", {"symbol": sym, "startTime": st, "endTime": first - 1, "limit": 1000}) or []
            cur = c.executemany("INSERT OR IGNORE INTO bn_funding VALUES(?,?,?,?)",
                                [(coin, int(r["fundingTime"]), float(r["fundingRate"]), None) for r in rows])
            added["bn_funding"] += cur.rowcount
            if len(rows) < 1000:
                break
            st = int(rows[-1]["fundingTime"]) + 1
        c.commit()
    c.execute("INSERT OR REPLACE INTO bn_meta VALUES('rest_fill', ?)", (json.dumps(
        {"at": datetime.now(timezone.utc).isoformat(), "from": "2025-08-01", "rows_added": added, "calls": rest.calls,
         "note": "klines and funding filled from Binance public REST; metrics cannot be (REST keeps 30 days)"}),))
    c.commit()
    log(f"fill done: {added}, {rest.calls} calls")


if __name__ == "__main__":
    main()
