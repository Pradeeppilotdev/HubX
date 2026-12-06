#!/usr/bin/env python3
"""BACKTEST data pull (separate store: backtest/data/bt.sqlite; never touches the live store).

Stage 1: daily candles for every listed (non-delisted) perp -> rebuild the daily top-N universe from candle notional.
Stage 2: 4h, 1h (Hyperliquid caps at the latest 5000 bars) and funding history for the union of daily universes.
Paced slower than the live lane (they share this IP's rate-limit budget).
"""
import json, os, sys, time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from store import Api, open_db, kv_set, kv_get, DAY, HOUR

CFG = json.load(open(os.path.join(os.path.dirname(HERE), "config.local.json")))
BT = json.load(open(os.path.join(HERE, "bt_config.json")))
os.makedirs(os.path.join(HERE, "data"), exist_ok=True)


def log(*a):
    print(datetime.now(timezone.utc).strftime("%H:%M:%S"), *a, flush=True)


def main():
    api = Api(BT["api_spacing_s"])
    c = open_db(os.path.join(HERE, "data", "bt.sqlite"))
    now = int(time.time() * 1000)
    end = now - now % DAY  # replay runs up to today 00:00 UTC
    start = end - BT["days"] * DAY
    kv_set(c, "period", {"start": start, "end": end})
    meta, ctxs = api.post({"type": "metaAndAssetCtxs"})
    cross = {n: v for n, v in api.post({"type": "predictedFundings"})}
    listed = [u["name"] for u in meta["universe"] if not u.get("isDelisted")]
    delisted = [u["name"] for u in meta["universe"] if u.get("isDelisted")]
    maxlev = {u["name"]: u.get("maxLeverage") for u in meta["universe"]}
    kv_set(c, "meta", {"listed": listed, "delisted": delisted, "max_leverage": maxlev})

    # ---- stage 1: daily candles for every listed perp
    done = set(kv_get(c, "daily_done", []))
    for i, n in enumerate(listed):
        if n in done:
            continue
        rows = api.post({"type": "candleSnapshot", "req": {"coin": n, "interval": "1d",
                                                          "startTime": start - BT["daily_lookback_days"] * DAY, "endTime": now}})
        c.executemany("INSERT OR REPLACE INTO bars VALUES(?,?,?,?,?,?,?,?)",
                      [(n, "1d", r["t"], float(r["o"]), float(r["h"]), float(r["l"]), float(r["c"]), float(r["v"])) for r in rows])
        done.add(n)
        kv_set(c, "daily_done", sorted(done))
        c.commit()
        if i % 25 == 0:
            log(f"daily {i}/{len(listed)}")

    # ---- universe per day: top-N by the PREVIOUS day's candle notional (what the 00:05 refresh would have seen)
    excl = set(CFG["stable_exclude"]) | set(CFG["manual_exclude"])
    hyperp_now = {n for n in listed if n not in CFG["force_include"] and
                  not any(v != "HlPerp" and info and info.get("fundingRate") is not None for v, info in cross.get(n, []))}
    vol = {}
    for n, t, v, cl in c.execute("SELECT coin, t, v, c FROM bars WHERE iv='1d'"):
        vol.setdefault(t, []).append((v * cl, n))
    universe = {}
    for d in range(start, end, DAY):
        prev = sorted((x for x in vol.get(d - DAY, []) if x[1] not in excl and x[1] not in hyperp_now), reverse=True)
        universe[d] = [n for _, n in prev[:CFG["universe_size"]]]
    union = sorted({n for u in universe.values() for n in u})
    kv_set(c, "universe", {str(k): v for k, v in universe.items()})
    kv_set(c, "union", union)
    kv_set(c, "excluded", {"stables_manual": sorted(excl & set(listed)), "hyperp_by_current_status": sorted(hyperp_now)})
    log(f"universe union: {len(union)} coins")
    c.commit()

    # ---- stage 2: 4h, 1h, funding for the union
    done2 = set(kv_get(c, "deep_done", []))
    for i, n in enumerate(union):
        if n in done2:
            continue
        for iv, back in (("4h", start - BT["bars4h_lookback_days"] * DAY), ("1h", now - 5000 * HOUR)):
            rows = api.post({"type": "candleSnapshot", "req": {"coin": n, "interval": iv, "startTime": back, "endTime": now}})
            c.executemany("INSERT OR REPLACE INTO bars VALUES(?,?,?,?,?,?,?,?)",
                          [(n, iv, r["t"], float(r["o"]), float(r["h"]), float(r["l"]), float(r["c"]), float(r["v"])) for r in rows])
        in_days = [d for d, u in universe.items() if n in u]
        st = min(in_days) - BT["funding_lookback_days"] * DAY   # z-score window + random-baseline window
        f_end = min(now, max(in_days) + 8 * DAY)                 # funding over the longest hold
        while True:
            rows = api.post({"type": "fundingHistory", "coin": n, "startTime": st, "endTime": f_end})
            if not rows:
                break
            c.executemany("INSERT OR REPLACE INTO funding VALUES(?,?,?)", [(n, r["time"], float(r["fundingRate"])) for r in rows])
            if len(rows) < 500:
                break
            st = rows[-1]["time"] + 1
        done2.add(n)
        kv_set(c, "deep_done", sorted(done2))
        c.commit()
        log(f"deep {i + 1}/{len(union)} {n}")
    log(f"fetch complete, {api.calls} API calls")


if __name__ == "__main__":
    main()
