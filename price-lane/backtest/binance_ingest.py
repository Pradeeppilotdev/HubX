#!/usr/bin/env python3
"""BACKTEST: load Codex's Binance history (backtest/binance/, layout and coverage in manifest.json) into data/bn.sqlite.

Layout: binance/<SYMBOL>/{metrics.csv, klines_1h.csv, spot_klines_1h.csv, fundingRate.csv}, binance/deribit/<COIN>_DVOL_1h.csv.
Coin <-> symbol comes from manifest symbol_map / spot_symbol_map (Hyperliquid names, kPEPE -> 1000PEPEUSDT).

Compact by design (the box has a 29 GB disk shared with the live lanes):
- bn_m15: one row per coin per 15-min slot = the latest 5-min metrics print in (slot - 15 min, slot]:
  OI (base, USD), long/short ratios (global accounts, top-trader accounts, top-trader positions), taker buy/sell ratio.
- bn_k1h / bn_s1h: perp / spot 1h klines with taker-buy base volume (CVD). Spot times arrive in microseconds.
- bn_funding, bn_dvol (Deribit DVOL 1h, BTC/ETH).
- bn_liqs / bn_liq_minutes stay empty: Binance publishes no USD-M liquidation history (manifest: liquidationSnapshot).
Refuses to start with less than 3 GB free.
"""
import csv, json, os, shutil, sqlite3, sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("BN_SRC", os.path.join(HERE, "binance"))
DB = os.environ.get("BN_DB", os.path.join(HERE, "data", "bn.sqlite"))
SLOT = 15 * 60_000


def log(*a):
    print(datetime.now(timezone.utc).strftime("%H:%M:%S"), *a, flush=True)


def ms(v):
    x = int(float(v))
    return x // 1000 if x > 10 ** 14 else x


def dt_ms(s):
    return int(datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp() * 1000)


def fl(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def rows(path):
    with open(path, newline="") as fh:
        yield from csv.DictReader(fh)


def main():
    if shutil.disk_usage(os.path.dirname(DB)).free < 3 * 1024 ** 3:
        sys.exit("less than 3 GB free: not starting (live lanes share this disk)")
    man = json.load(open(os.path.join(SRC, "manifest.json")))
    if os.path.exists(DB):
        os.remove(DB)
    c = sqlite3.connect(DB)
    c.executescript("""
    PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
    CREATE TABLE bn_m15(coin TEXT, ts INTEGER, oi REAL, oi_usd REAL, ls_g REAL, ls_ta REAL, ls_tp REAL, taker REAL,
        PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    CREATE TABLE bn_k1h(coin TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, tbv REAL, qv REAL, tbq REAL,
        PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    CREATE TABLE bn_s1h(coin TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, tbv REAL, qv REAL, tbq REAL,
        PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    -- metrics as known at each 1h bar close T: the latest print whose known_at (label + 5 min) <= T and is <= 10 min old,
    -- i.e. label in [T - 15 min, T - 5 min] (SPEC section 12)
    CREATE TABLE bn_h1m(coin TEXT, ts INTEGER, oi REAL, ls_g REAL, ls_tp REAL, PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    CREATE TABLE bn_funding(coin TEXT, ts INTEGER, rate REAL, interval_h REAL, PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    CREATE TABLE bn_dvol(coin TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    CREATE TABLE bn_liqs(coin TEXT, ts INTEGER, liq_side TEXT, usd REAL);
    CREATE INDEX bn_liqs_ct ON bn_liqs(coin, ts);
    CREATE TABLE bn_liq_minutes(minute INTEGER PRIMARY KEY);
    CREATE VIEW bn_oi15 AS SELECT coin, ts, oi, CASE WHEN oi > 0 THEN oi_usd / oi END AS mark, NULL AS premium
        FROM bn_m15 WHERE oi > 0;
    """)
    perp = {sym: coin for coin, sym in man["symbol_map"].items()}
    spot = {sym: coin for coin, sym in man.get("spot_symbol_map", {}).items()}
    for i, sym in enumerate(sorted(set(perp) | set(spot))):
        d = os.path.join(SRC, sym)
        coin = perp.get(sym) or spot.get(sym)
        p = os.path.join(d, "metrics.csv")
        if sym in perp and os.path.exists(p):
            slots, hours = {}, {}
            for r in rows(p):
                ts = dt_ms(r["create_time"])
                hT = -(-(ts + 5 * 60_000) // 3_600_000) * 3_600_000
                if ts >= hT - 15 * 60_000 and (hT not in hours or ts >= hours[hT][0]):
                    hours[hT] = (ts, fl(r["sum_open_interest"]), fl(r["count_long_short_ratio"]),
                                 fl(r["sum_toptrader_long_short_ratio"]))
                q = -(-ts // SLOT) * SLOT  # a print is filed under the first slot at or after its own time
                if q not in slots or ts >= slots[q][0]:
                    slots[q] = (ts, fl(r["sum_open_interest"]), fl(r["sum_open_interest_value"]), fl(r["count_long_short_ratio"]),
                                fl(r["count_toptrader_long_short_ratio"]), fl(r["sum_toptrader_long_short_ratio"]),
                                fl(r["sum_taker_long_short_vol_ratio"]))
            c.executemany("INSERT INTO bn_m15 VALUES(?,?,?,?,?,?,?,?)", ((coin, q, *v[1:]) for q, v in slots.items()))
            c.executemany("INSERT INTO bn_h1m VALUES(?,?,?,?,?)", ((coin, h, *v[1:]) for h, v in hours.items()))
        for fn, tbl, on in (("klines_1h.csv", "bn_k1h", sym in perp), ("spot_klines_1h.csv", "bn_s1h", sym in spot)):
            p = os.path.join(d, fn)
            if on and os.path.exists(p):
                c.executemany(f"INSERT OR REPLACE INTO {tbl} VALUES(?,?,?,?,?,?,?,?,?,?)",
                              ((coin, ms(r["open_time"]), fl(r["open"]), fl(r["high"]), fl(r["low"]), fl(r["close"]),
                                fl(r["volume"]), fl(r["taker_buy_volume"]), fl(r["quote_volume"]),
                                fl(r["taker_buy_quote_volume"])) for r in rows(p)))
        p = os.path.join(d, "fundingRate.csv")
        if sym in perp and os.path.exists(p):
            c.executemany("INSERT OR REPLACE INTO bn_funding VALUES(?,?,?,?)",
                          ((coin, ms(r["calc_time"]), fl(r["last_funding_rate"]), fl(r["funding_interval_hours"])) for r in rows(p)))
        c.commit()
        if i % 25 == 0:
            log(f"{i + 1} symbols loaded")
    for coin, info in (man.get("deribit_dvol") or {}).items():
        p = os.path.join(SRC, "deribit", os.path.basename(info["file"]))
        if os.path.exists(p):
            c.executemany("INSERT OR REPLACE INTO bn_dvol VALUES(?,?,?,?,?,?)",
                          ((coin, ms(r["timestamp"]), fl(r["open"]), fl(r["high"]), fl(r["low"]), fl(r["close"])) for r in rows(p)))
    cov = {}
    for tbl in ("bn_m15", "bn_h1m", "bn_k1h", "bn_s1h", "bn_funding", "bn_dvol", "bn_liqs"):
        r = c.execute(f"SELECT COUNT(DISTINCT coin), MIN(ts), MAX(ts), COUNT(*) FROM {tbl}").fetchone()
        cov[tbl] = {"coins": r[0], "first": r[1], "last": r[2], "rows": r[3]}
    c.execute("CREATE TABLE bn_meta(k TEXT PRIMARY KEY, v TEXT)")
    c.execute("INSERT INTO bn_meta VALUES('coverage', ?)", (json.dumps(cov),))
    c.execute("INSERT INTO bn_meta VALUES('load', ?)", (json.dumps(
        {k: man.get(k) for k in ("source", "start_date", "end_date", "generated_at", "unmatched_coins",
                                 "unmatched_spot_coins", "liquidationSnapshot")}),))
    c.commit()
    log(f"ingest done, {os.path.getsize(DB) / 1e6:.0f} MB")
    for k, v in cov.items():
        log(f"  {k}: {v['coins']} coins, {v['rows']} rows")


if __name__ == "__main__":
    main()
