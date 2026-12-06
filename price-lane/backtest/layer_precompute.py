#!/usr/bin/env python3
"""BACKTEST: run the section-12 derivatives layer (src/derivs.py, live code) over every hour of the replay period for every
coin in the backtest universe; store one compact code per (coin, bar-close hour) in data/layer.sqlite.
Hours start 130 days before the period (z needs 30-90 days of prior slopes) and end 8 days after it (4h exit checkpoints)."""
import json, os, sqlite3, sys, time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
import derivs
from store import kv_get, DAY, HOUR

CFG = json.load(open(os.path.join(os.path.dirname(HERE), "config.local.json")))
T = CFG["thresholds"]


def log(*a):
    print(datetime.now(timezone.utc).strftime("%H:%M:%S"), *a, flush=True)


def main():
    bt = sqlite3.connect(os.path.join(HERE, "data", "bt.sqlite"))
    per, union = kv_get(bt, "period"), kv_get(bt, "union")
    bn = sqlite3.connect(os.path.join(HERE, "data", "bn.sqlite"))
    out = os.path.join(HERE, "data", "layer.sqlite")
    if os.path.exists(out):
        os.remove(out)
    L = sqlite3.connect(out)
    L.executescript("PRAGMA journal_mode=OFF; CREATE TABLE layer(coin TEXT, ts INTEGER, code TEXT, PRIMARY KEY(coin, ts)) WITHOUT ROWID;"
                    "CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);")
    t0, t1 = per["start"] - 130 * DAY, per["end"] + 8 * DAY
    keep_from = per["start"]
    have = {r[0] for r in bn.execute("SELECT DISTINCT coin FROM bn_k1h")}
    stats = {"coins_with_binance_perp": 0, "coins_without": []}
    t_start = time.time()
    for i, coin in enumerate(union):
        if coin not in have:
            stats["coins_without"].append(coin)
            continue
        stats["coins_with_binance_perp"] += 1
        H = derivs.Hourly(bn, coin, t0, t1, T)
        want = {t for t in H.ts if t >= keep_from}
        res = derivs.run(H, T, want)
        L.executemany("INSERT INTO layer VALUES(?,?,?)", ((coin, t, derivs.encode(r)) for t, r in res.items()))
        L.commit()
        log(f"{i + 1}/{len(union)} {coin}: {len(res)} hours, {time.time() - t_start:.0f}s")
    L.execute("INSERT INTO meta VALUES('stats', ?)", (json.dumps(stats),))
    L.commit()
    log(f"layer done: {stats['coins_with_binance_perp']} coins with Binance perp, {len(stats['coins_without'])} without")


if __name__ == "__main__":
    main()
