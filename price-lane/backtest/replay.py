#!/usr/bin/env python3
"""BACKTEST — historical replay of the live price-lane engine. Never mixed with the live track record.

- Same code (src/engine.py, src/decide.py), same config.local.json thresholds; no tuning.
- Evaluated once a day at 00:00 UTC with only data that existed then: closed candles, funding prints <= 00:00.
- No history exists for OI, premium, liquidations, predictedFundings or the order book: those readings run as
  WARMING_UP / NO_DATA exactly as the live engine treats missing data.
- Same hysteresis state machine and episode counting; scoring per SPEC section 9 plus fees and funding.
Outputs: backtest/out/backtest_report.json, backtest/out/BACKTEST_REPORT.md, backtest/data/bt.sqlite (episodes, scores).

BT_MODE=deriv: same replay, plus Binance USD-M history (backtest/data/bn.sqlite, from binance_ingest.py) fed into the
live derivatives rules: 15-min Binance OI as the engine's OI snapshots (price/OI matrix, blocks, exhaustion), the last
settled Binance funding as the cross-venue reference, Binance liquidations where they exist. Coins with no Binance perp
run price + Hyperliquid funding only. Long/short ratios and CVD are recorded as readings only: the live engine and
SPEC.md have no rule for them. Outputs go to data/bt_deriv.sqlite and out/*_deriv.*; the price-only run is untouched.
"""
import bisect, json, math, os, random, sqlite3, statistics, sys, time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from store import open_db, kv_get, closed_bars, DAY, HOUR
import engine, decide

CFG = json.load(open(os.path.join(os.path.dirname(HERE), "config.local.json")))
T = dict(CFG["thresholds"])
BT = json.load(open(os.path.join(HERE, "bt_config.json")))
FEE = BT["taker_fee"]
SIDE = {"BUY_ZONE": 1, "SHORT_ZONE": -1, "AVOID": -1, "EXTENDED": -1, "EXTENDED_DOWN": 1}
TRADES = ("BUY_ZONE", "SHORT_ZONE")
HZ = {"24h": DAY, "7d": 7 * DAY}
MODE = os.environ.get("BT_MODE", "price")
assert MODE in ("price", "deriv", "b13", "full"), MODE
SUF = "" if MODE == "price" else "_" + MODE
LAYER = MODE in ("b13", "full")  # section 12 derivatives layer on top of the live-rules (deriv) run
T["deriv_layer"] = MODE if LAYER else "off"
import derivs


def open_bt():
    """price: data/bt.sqlite as before. deriv: a fresh data/bt_deriv.sqlite for outputs, with bt.sqlite (candles, HL funding)
    and bn.sqlite (Binance) attached read-only; TEMP views shadow the engine's oi_snapshots / liqs / liq_heartbeat."""
    if MODE == "price":
        c = open_db(os.path.join(HERE, "data", "bt.sqlite"))
        c.executescript("""
        CREATE TABLE IF NOT EXISTS liqs(ts INTEGER, venue TEXT, symbol TEXT, coin TEXT, liq_side TEXT, qty REAL, price REAL, usd REAL);
        CREATE TABLE IF NOT EXISTS liq_heartbeat(minute INTEGER PRIMARY KEY, venue TEXT);""")
        return c
    out = os.path.join(HERE, "data", f"bt{SUF}.sqlite")
    if os.path.exists(out):
        os.remove(out)
    c = sqlite3.connect(out, timeout=30)
    c.execute("ATTACH DATABASE ? AS src", (os.path.join(HERE, "data", "bt.sqlite"),))
    c.execute("ATTACH DATABASE ? AS bn", (os.environ.get("BN_DB", os.path.join(HERE, "data", "bn.sqlite")),))
    if LAYER:
        c.execute("ATTACH DATABASE ? AS ly", (os.path.join(HERE, "data", "layer.sqlite"),))
    c.executescript("""
    CREATE TEMP TABLE bt_off(coin TEXT PRIMARY KEY);
    CREATE TEMP VIEW oi_snapshots AS SELECT coin, ts, oi, mark, premium FROM bn.bn_oi15
        WHERE NOT EXISTS (SELECT 1 FROM temp.bt_off o WHERE o.coin = bn_oi15.coin);
    CREATE TEMP VIEW liqs AS SELECT ts, 'binance' AS venue, NULL AS symbol, coin, liq_side, NULL AS qty, NULL AS price, usd
        FROM bn.bn_liqs;
    CREATE TEMP VIEW liq_heartbeat AS SELECT minute, 'binance' AS venue FROM bn.bn_liq_minutes
        WHERE NOT EXISTS (SELECT 1 FROM temp.bt_off);
    """)
    return c


class Binance:
    """Per-coin Binance history, read as of the evaluation time only (ts <= D). Indexed point queries, nothing cached
    (the box has 2 GB)."""

    def __init__(self, c, coin):
        self.c, self.coin = c, coin

    def _one(self, sql, *a):
        return self.c.execute(sql, (self.coin, *a)).fetchone()

    def oi_at(self, D, tol):
        r = self._one("SELECT ts, oi FROM bn.bn_oi15 WHERE coin=? AND ts<=? ORDER BY ts DESC LIMIT 1", D)
        return r[1] if r and D - r[0] <= tol else None

    def cross_at(self, D):
        """Last settled Binance funding <= D as the cross-venue reference (live uses the predicted next rate)."""
        rs = self.c.execute("SELECT ts, rate, interval_h FROM bn.bn_funding WHERE coin=? AND ts<=? ORDER BY ts DESC LIMIT 2",
                            (self.coin, D)).fetchall()
        if not rs or D - rs[0][0] > 9 * HOUR:
            return None
        ts, rate, ih = rs[0]
        if not ih:
            ih = round((ts - rs[1][0]) / HOUR) if len(rs) > 1 else 8
        return [("BinPerp", {"fundingRate": rate, "fundingIntervalHours": ih or 8})]

    def cvd(self, D):
        """Closed 1h bars in the 24h before D: taker-buy minus taker-sell base volume vs the price move (reading only)."""
        bars = self.c.execute("SELECT ts, o, c, v, tbv FROM bn.bn_k1h WHERE coin=? AND ts>=? AND ts<=? ORDER BY ts",
                              (self.coin, D - DAY, D - HOUR)).fetchall()
        if len(bars) < 20 or any(b[4] is None for b in bars):
            return None, None
        delta = sum(2 * b[4] - b[3] for b in bars)
        dpx = bars[-1][2] / bars[0][1] - 1
        if delta == 0 or dpx == 0:
            return delta, None
        return delta, "CONFIRMS" if (delta > 0) == (dpx > 0) else "DIVERGES"

    def ls_at(self, D):
        r = self._one("SELECT ts, ls_g FROM bn.bn_m15 WHERE coin=? AND ts<=? AND ls_g IS NOT NULL ORDER BY ts DESC LIMIT 1", D)
        return r[1] if r and D - r[0] <= HOUR else None


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d")


def log(*a):
    print(datetime.now(timezone.utc).strftime("%H:%M:%S"), *a, flush=True)


class Prices:
    """Per-coin price/funding access for scoring: 1h bars where Hyperliquid still serves them, else 4h."""

    def __init__(self, c, coin):
        self.b1 = c.execute("SELECT t,o,h,l,c FROM bars WHERE coin=? AND iv='1h' ORDER BY t", (coin,)).fetchall()
        self.b4 = c.execute("SELECT t,o,h,l,c FROM bars WHERE coin=? AND iv='4h' ORDER BY t", (coin,)).fetchall()
        self.t1 = [b[0] for b in self.b1]
        self.t4 = [b[0] for b in self.b4]
        f = c.execute("SELECT t, rate FROM funding WHERE coin=? ORDER BY t", (coin,)).fetchall()
        self.ft = [x[0] for x in f]
        self.fcum = [0.0]
        for _, r in f:
            self.fcum.append(self.fcum[-1] + r)

    def res(self, start):
        """1h if 1h bars exist from `start`, else 4h."""
        return ("1h", self.b1, self.t1) if self.t1 and self.t1[0] <= start else ("4h", self.b4, self.t4)

    def px_at(self, ts, bars, ts_list):
        i = bisect.bisect_left(ts_list, ts)
        return bars[i][1] if i < len(bars) else None

    def path(self, start, end, bars, ts_list):
        i, j = bisect.bisect_left(ts_list, start), bisect.bisect_left(ts_list, end)
        return bars[i:j]

    def funding(self, start, end):
        """Sum of hourly funding prints in (start, end]: what a long pays (a short receives)."""
        i, j = bisect.bisect_right(self.ft, start), bisect.bisect_right(self.ft, end)
        return self.fcum[j] - self.fcum[i]

    def last_rate(self, ts):
        i = bisect.bisect_right(self.ft, ts) - 1
        return (self.fcum[i + 1] - self.fcum[i]) if i >= 0 else 0.0


def net_r(label, ret_long, fsum):
    """Trades: side*ret - round-trip taker fees - side*funding. 'No long'/'no short' calls: minus the net
    return of the position that was avoided (a correct avoid scores positive)."""
    s = SIDE[label]
    if label in TRADES:
        return s * ret_long - 2 * FEE - s * fsum
    q = -s  # the avoided position: AVOID/EXTENDED avoid a long (+1); EXTENDED_DOWN avoids a short (-1)
    return -(q * ret_long - 2 * FEE - q * fsum)


def random_baseline(P, label, publish, h):
    """Same coin, same verdict treatment, entries at every bar in the 90 days before publish (exit <= publish)."""
    name, bars, ts = P.res(publish - BT.get("random_days", 90) * DAY - h)
    i0 = bisect.bisect_left(ts, publish - 90 * DAY - h)
    i1 = bisect.bisect_left(ts, publish)
    close_at = {}
    for t, o, hi, lo, cl in bars[i0:i1]:
        close_at[t] = o  # price at time t = open of the bar starting at t (same as px_at)
    rs = []
    for t, p in close_at.items():
        if t >= publish - 90 * DAY and t + h <= publish and (t + h) in close_at:
            rs.append(net_r(label, close_at[t + h] / p - 1, P.funding(t, t + h)))
    return (sum(rs) / len(rs), len(rs), name) if rs else (None, 0, name)


def tier_of(c, coin, now):
    if coin in CFG["major_coins"]:
        return "MAJOR"
    d = closed_bars(c, coin, "1d", now, 7)
    if len(d) >= 3:
        v = sorted(k["v"] * k["c"] for k in d)
        med = v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2
        if med >= T["major_median_ntl_usd"]:
            return "MAJOR"
    return "ALT"


def block_ci(pairs, block_days, iters, seed=11):
    """90% interval of a mean, resampling blocks of `block_days` days (pairs = [(day_ms, x)])."""
    by = {}
    for d, x in pairs:
        by.setdefault(d // (block_days * DAY), []).append(x)
    keys = list(by)
    if len(keys) < 2:
        return None
    rng = random.Random(seed)
    ms = []
    for _ in range(iters):
        xs = [x for k in (rng.choice(keys) for _ in keys) for x in by[k]]
        ms.append(sum(xs) / len(xs))
    ms.sort()
    return [round(ms[int(0.05 * iters)], 6), round(ms[int(0.95 * iters) - 1], 6)]


def main():
    t0 = time.time()
    c = open_bt()
    c.executescript("""
    DROP TABLE IF EXISTS main.bt_episodes; DROP TABLE IF EXISTS main.bt_scores; DROP TABLE IF EXISTS main.bt_panel;
    CREATE TABLE bt_episodes(id TEXT PRIMARY KEY, coin TEXT, label TEXT, prev_label TEXT, tier TEXT, published_ms INTEGER,
        ref REAL, atrd REAL, t1 REAL, inv REAL, inputs_sha256 TEXT, size REAL, dverdict TEXT, dunknown INTEGER);
    CREATE TABLE bt_scores(episode_id TEXT, horizon TEXT, res TEXT, ret_long REAL, funding_sum REAL, r_gross REAL, r_net REAL,
        outcome TEXT, mfe_atr REAL, mae_atr REAL, rand_net REAL, rand_n INTEGER, bh_net REAL, r_ckpt REAL, ckpt_exit INTEGER,
        PRIMARY KEY(episode_id, horizon));
    CREATE TABLE bt_panel(day INTEGER, coin TEXT, label TEXT, tier TEXT, fwd_24h REAL, fwd_7d REAL,
        oi_state TEXT, cross_tag TEXT, liq_status TEXT, cvd_24h REAL, cvd_vs_px TEXT, ls_global REAL, dlayer TEXT,
        PRIMARY KEY(day, coin));
    """)
    per = kv_get(c, "period")
    uni = {int(k): v for k, v in kv_get(c, "universe").items()}
    maxlev = kv_get(c, "meta")["max_leverage"]
    days = sorted(d for d in uni if per["start"] <= d < per["end"])
    smoke = int(os.environ.get("BT_SMOKE_DAYS", "0"))
    if smoke:  # quick check while the fetch is still running: last N days, coins whose deep data is in
        ready = set(kv_get(c, "deep_done", []))
        days = days[-smoke:]
        uni = {d: [n for n in v if n in ready] for d, v in uni.items()}
    states, prices, bnc = {}, {}, {}
    tol = T["snapshot_tolerance_min"] * 60_000
    import hashlib
    n_ep = 0
    for di, D in enumerate(days):
        for rank, n in enumerate(uni[D], 1):
            if n not in prices:
                prices[n] = Prices(c, n)
            P = prices[n]
            d1 = c.execute("SELECT o, v, c FROM bars WHERE coin=? AND iv='1d' AND t=?", (n, D)).fetchone()
            prev = c.execute("SELECT v, c FROM bars WHERE coin=? AND iv='1d' AND t=?", (n, D - DAY)).fetchone()
            name, bars, ts = P.res(D)
            mark = P.px_at(D, bars, ts) or (d1[0] if d1 else None)
            if mark is None:
                continue  # not listed yet at D
            ctx = {"markPx": mark, "oraclePx": mark, "midPx": mark, "premium": None, "openInterest": "0",
                   "funding": P.last_rate(D), "dayNtlVlm": (prev[0] * prev[1]) if prev else 0.0, "prevDayPx": None}
            st = states.setdefault(n, {})
            tier = tier_of(c, n, D)
            cross, cvd, cvs, lsg = None, None, None, None
            if MODE != "price":
                if n not in bnc:
                    bnc[n] = Binance(c, n)
                B = bnc[n]
                c.execute("DELETE FROM temp.bt_off")
                oi = B.oi_at(D, tol)
                if oi is None:  # no Binance perp / no OI print at D: the engine sees no snapshots and no liq coverage
                    c.execute("INSERT INTO temp.bt_off VALUES(?)", (n,))
                else:
                    ctx["openInterest"] = str(oi)
                cross = B.cross_at(D)
                cvd, cvs = B.cvd(D)
                lsg = B.ls_at(D)
            R, X = engine.compute(c, n, ctx, {"maxLeverage": maxlev.get(n) or 1}, tier, rank, cross,
                                  engine.book_reading(None, tier == "MAJOR"), st, D, CFG)
            if X["n_daily"] == 0:
                continue
            if LAYER:
                X["deriv"] = derivs.decode((c.execute("SELECT code FROM ly.layer WHERE coin=? AND ts=?", (n, D)).fetchone()
                                           or [None])[0])
            label, reason, action, hyst, extra = decide.publish(n, X, st, D, T)
            dv = X.get("deriv_verdict")
            dl = None
            if dv:  # a zone candidate reached the derivatives layer today
                dl = ("blocked:" + ",".join(dv["blocked"]) if dv["blocked"] else
                      "inert" if dv["note"].startswith("derivatives layer inert") else
                      "confirmed" if dv["confirmed"] else "plain") + (":unknown" if dv["unknown"] else "")
            pub = st["published"]
            # daily panel (labels as published that day) for the cross-sectional question
            f24 = P.px_at(D + DAY, bars, ts)
            n7, b7, t7 = P.res(D)
            f7 = P.px_at(D + 7 * DAY, b7, t7)
            c.execute("INSERT OR REPLACE INTO bt_panel VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (D, n, label, tier, (f24 / mark - 1) if f24 and D + DAY <= per["end"] else None,
                       (f7 / mark - 1) if f7 and D + 7 * DAY <= per["end"] else None,
                       R.get("oi_matrix", {}).get("state"), X.get("cross_tag"), R.get("liquidations", {}).get("status"),
                       cvd, cvs, lsg, dl))
            if st.get("episode_since") != pub["since"]:
                inputs = {"coin": n, "label": pub["label"], "published_at": iso(D),
                          "readings": {k: v for k, v in R.items() if k != "hysteresis"}, "action": action}
                h = hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
                eid = f"bt-{n}-{D // 1000}"
                t1 = inv = None
                size, dverd, dunk = 1.0, None, None
                if pub["label"] in TRADES and action:
                    t1, inv = action["targets"][0], action["invalidation"]
                    size = action.get("size_multiplier", 1.0)
                    dd = action.get("derivatives")
                    if dd:
                        dverd = "inert" if dd["note"].startswith("derivatives layer inert") else dd["verdict"]
                        dunk = int(bool(dd["inputs_unknown"]))
                c.execute("INSERT INTO bt_episodes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (eid, n, pub["label"], st.get("episode_label"), tier, D, mark, X.get("atrd"), t1, inv, h,
                           size, dverd, dunk))
                st.update(episode_since=pub["since"], episode_label=pub["label"])
                n_ep += 1
        if di % 30 == 0:
            c.commit()
            log(f"day {di + 1}/{len(days)} {iso(D)}: {n_ep} episodes")
    c.commit()
    log(f"replay done: {len(days)} days, {n_ep} episodes, {time.time() - t0:.0f}s")

    # ---- scoring (section 9 + fees + funding)
    rows = c.execute("SELECT id, coin, label, tier, published_ms, ref, atrd, t1, inv FROM bt_episodes").fetchall()
    for eid, n, label, tier, pub, ref, atrd, t1, inv in rows:
        if label not in SIDE:
            continue
        P = prices.get(n) or Prices(c, n)
        s = SIDE[label]
        for hz, h in HZ.items():
            if pub + h > per["end"]:
                continue  # censored: horizon runs past the end of the data
            name, bars, ts = P.res(pub)
            p_end = P.px_at(pub + h, bars, ts)
            if p_end is None:
                continue
            ret = p_end / ref - 1
            fs = P.funding(pub, pub + h)
            path = P.path(pub, pub + h, bars, ts)
            outcome = None
            if label in TRADES and t1 is not None:
                outcome = "OPEN"
                for _, _, hi, lo, _ in path:
                    if (lo <= inv) if s > 0 else (hi >= inv):
                        outcome = "LOSS"
                        break
                    if (hi >= t1) if s > 0 else (lo <= t1):
                        outcome = "WIN"
                        break
            mfe = mae = None
            if path and atrd:
                hh, ll = max(b[2] for b in path), min(b[3] for b in path)
                mfe, mae = ((hh - ref) / atrd, (ref - ll) / atrd) if s > 0 else ((ref - ll) / atrd, (hh - ref) / atrd)
            rnd, rn, _ = random_baseline(P, label, pub, h)
            # section 12 exit review: hold to the horizon, or exit at the first closed 4h checkpoint where B1 (longs) /
            # S2 (shorts) fires. Stops/targets are ignored here, exactly as in the plain horizon return.
            r_ck, ck = None, None
            if MODE == "full" and label in TRADES:
                rule = "B1" if s > 0 else "S2"
                r_ck, ck = net_r(label, ret, fs), 0
                t = (pub // (4 * HOUR) + 1) * 4 * HOUR
                while t < pub + h:
                    code = c.execute("SELECT code FROM ly.layer WHERE coin=? AND ts=?", (n, t)).fetchone()
                    d = derivs.decode(code[0]) if code else None
                    if d and d["rules"][rule] is True:
                        p_x = P.px_at(t, bars, ts)
                        if p_x:
                            r_ck, ck = net_r(label, p_x / ref - 1, P.funding(pub, t)), 1
                        break
                    t += 4 * HOUR
            c.execute("INSERT INTO bt_scores VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (eid, hz, name, ret, fs, s * ret, net_r(label, ret, fs), outcome, mfe, mae, rnd, rn,
                       ret - 2 * FEE - fs, r_ck, ck))
    c.commit()
    log("scoring done")
    report(c, per, days, uni, t0)


def report(c, per, days, uni, t0):
    iters = BT["bootstrap_iters"]
    sc = c.execute("""SELECT e.label, e.tier, e.published_ms, s.horizon, s.res, s.r_gross, s.r_net, s.outcome, s.mfe_atr,
                             s.mae_atr, s.rand_net, s.bh_net, s.funding_sum, s.ret_long
                      FROM bt_scores s JOIN bt_episodes e ON e.id = s.episode_id""").fetchall()
    groups = {}
    for lab, tier, pub, hz, *rest in sc:
        for key in ((lab, "ALL", hz), (lab, tier, hz)):
            groups.setdefault(key, []).append((pub, *rest))
    stats = []
    for (lab, tier, hz), g in sorted(groups.items()):
        rg, rn = [x[2] for x in g], [x[3] for x in g]
        edge = [(x[0], x[3] - x[7]) for x in g if x[7] is not None]
        outs = [x[4] for x in g if x[4]]
        mf, ma = [x[5] for x in g if x[5] is not None], [x[6] for x in g if x[6] is not None]
        blk = 1 if hz == "24h" else 7
        stats.append({
            "verdict": lab, "tier": tier, "horizon": hz, "n_episodes": len(g),
            "path_resolution": {"1h": sum(1 for x in g if x[1] == "1h"), "4h": sum(1 for x in g if x[1] == "4h")},
            "hit_rate_net": round(sum(1 for r in rn if r > 0) / len(rn), 4),
            "path": {k: outs.count(k) for k in ("WIN", "LOSS", "OPEN")} if outs else "n/a (not a trade verdict)",
            "mean_r_gross": round(sum(rg) / len(rg), 6), "mean_r_net": round(sum(rn) / len(rn), 6),
            "median_r_net": round(statistics.median(rn), 6),
            "mean_r_net_ci90": block_ci([(x[0], x[3]) for x in g], blk, iters),
            "mean_funding_sum_long": round(sum(x[9] for x in g) / len(g), 6),
            "mean_mfe_atr": round(sum(mf) / len(mf), 4) if mf else None,
            "mean_mae_atr": round(sum(ma) / len(ma), 4) if ma else None,
            "baselines": {"do_nothing": 0.0,
                          "random_entry_mean_net": round(sum(x[7] for x in g if x[7] is not None) / len(edge), 6) if edge else None,
                          "buy_and_hold_mean_net": round(sum(x[8] for x in g) / len(g), 6)},
            "edge_vs_random_net": round(sum(e for _, e in edge) / len(edge), 6) if edge else None,
            "edge_vs_random_ci90": block_ci(edge, blk, iters),
            "ci_method": f"block bootstrap by publish day, {blk}-day blocks, {iters} resamples"})

    # ---- the headline: did AVOID / EXTENDED_DOWN coins underperform the rest of the universe on the same days?
    panel = c.execute("SELECT day, coin, label, fwd_24h, fwd_7d FROM bt_panel").fetchall()
    head = {}
    for lab in ("AVOID", "EXTENDED_DOWN", "BUY_ZONE", "SHORT_ZONE", "EXTENDED", "WAIT"):
        out = {}
        for hz, idx, blk in (("24h", 3, 1), ("7d", 4, 7)):
            by_day = {}
            for row in panel:
                if row[idx] is None:
                    continue
                by_day.setdefault(row[0], []).append((row[2] == lab, row[idx]))
            spreads, in_r, out_r, n_in = [], [], [], 0
            for d, xs in by_day.items():
                a = [r for f, r in xs if f]
                b = [r for f, r in xs if not f]
                if a and b:
                    spreads.append((d, sum(a) / len(a) - sum(b) / len(b)))
                    in_r += a
                    out_r += b
                    n_in += len(a)
            if spreads:
                out[hz] = {"days": len(spreads), "coin_days_labelled": n_in,
                           "mean_fwd_long_return_labelled": round(sum(in_r) / len(in_r), 6),
                           "mean_fwd_long_return_rest": round(sum(out_r) / len(out_r), 6),
                           "mean_daily_spread": round(sum(s for _, s in spreads) / len(spreads), 6),
                           "spread_ci90": block_ci(spreads, blk, iters),
                           "share_of_days_labelled_worse": round(sum(1 for _, s in spreads if s < 0) / len(spreads), 4)}
        head[lab] = out
    cnt = dict(c.execute("SELECT label, COUNT(*) FROM bt_episodes GROUP BY label").fetchall())
    panel_cnt = dict(c.execute("SELECT label, COUNT(*) FROM bt_panel GROUP BY label").fetchall())
    ex = kv_get(c, "excluded")
    meta = kv_get(c, "meta")
    union = kv_get(c, "union")
    first1h = c.execute("SELECT MIN(t) FROM bars WHERE iv='1h' AND coin='BTC'").fetchone()[0]
    rep = {
        "label": "BACKTEST — historical replay, not the live track record" +
                 ("" if MODE == "price" else " (price + Binance derivatives inputs)"),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "period": {"start": iso(per["start"]), "end_exclusive": iso(per["end"]), "eval_days": len(days),
                   "evaluation": "once a day at 00:00 UTC (live: every 15 min)"},
        "engine": "live src/engine.py + src/decide.py with config.local.json, unchanged (no tuning, no parameter search)",
        "universe": {"rule": "top 50 by the previous day's candle notional (v x close), daily",
                     "coins_ever_in_universe": len(union),
                     "excluded": ex,
                     "survivorship": f"{len(meta['delisted'])} perps delisted on Hyperliquid return no candles and could not be "
                                     "reconstructed; any of them that were top-50 during the year are missing (survivorship bias: "
                                     "the surviving coins likely look better than the full field). Hyperp/pre-launch exclusion uses "
                                     "today's CEX-listing status (look-ahead)."},
        "mode": MODE,
        **(price_inputs() if MODE == "price" else deriv_inputs(c)),
        **({"derivatives_layer": layer_info(c)} if LAYER else {}),
        "data_resolution": {"1h_bars_from": iso(first1h) if first1h else None,
                            "note": "Hyperliquid serves only the latest 5000 1h bars; episodes before that date use 4h bars for "
                                    "paths, prices and the random baseline (coarser: WIN/LOSS ordering within a 4h bar is unknown, "
                                    "a bar touching both counts as LOSS)."},
        "hysteresis_note": "same state machine; with one evaluation a day, 2-refresh confirmation takes 2 days (live: 15 min) and "
                           "the 60-min dwell never binds",
        "costs": {"taker_fee_each_side": FEE, "funding": "hourly prints summed over the hold; longs pay positive funding, shorts receive"},
        "scoring": "SPEC section 9 per episode; AVOID/EXTENDED scored as 'no long', EXTENDED_DOWN as 'no short' (net r = minus the "
                   "net return of the avoided position); random-entry baseline = same coin, same treatment, every bar in the prior 90 days",
        "episode_counts": cnt, "coin_days_by_label": panel_cnt,
        "headline_underperformance": head,
        **({"reading_only_diagnostics": diagnostics(c, iters)} if MODE != "price" else {}),
        "stats": stats,
        "runtime_s": round(time.time() - t0),
    }
    with open(os.path.join(HERE, "out", f"backtest_report{SUF}.json"), "w") as f:
        json.dump(rep, f, indent=1)
    log("report written")


def layer_info(c):
    dl = dict(c.execute("SELECT dlayer, COUNT(*) FROM bt_panel WHERE dlayer IS NOT NULL GROUP BY 1").fetchall())
    st = json.loads(c.execute("SELECT v FROM ly.meta WHERE k='stats'").fetchone()[0])
    ep = c.execute("SELECT label, dverdict, dunknown, COUNT(*) FROM bt_episodes WHERE label IN ('BUY_ZONE','SHORT_ZONE') "
                   "GROUP BY 1, 2, 3").fetchall()
    return {"mode": MODE,
            "rules": "B1-B3 blocks on BUY_ZONE only" if MODE == "b13" else
                     (f"full section 12: BUY/SHORT blocks and confirms, plain zones sized x{T['deriv_size_plain']}, size-only "
                      f"readings (stop x{T['deriv_size_stop_mult']}, size / {T['deriv_size_stop_mult']}), stop >= "
                      f"{T['deriv_stop_atr1h']} x ATR(14,1h), t1 >= {T['deriv_min_target_pct']}% or no call, 4h checkpoint "
                      "exit review (scored as a variant)"),
            "zone_candidate_days_by_layer_verdict": dl,
            "episodes_by_layer_verdict": [{"label": a, "layer": b, "inputs_unknown": d, "n": n} for a, b, d, n in ep],
            "coins_with_binance_perp": st["coins_with_binance_perp"], "coins_without_binance_perp": st["coins_without"],
            "unknown_rule": "a rule with any UNKNOWN input does not fire; 'inert' = no Binance perp data at that hour",
            "short_zone_reading": "SHORT_ZONE handled like BUY_ZONE: not blocked and not confirmed = plain zone at "
                                  f"x{T['deriv_size_plain']} size",
            "target_reading": f"the minimum target move ({T['deriv_min_target_pct']}%) is applied to t1 (the take-50% level "
                              "WIN is scored on)",
            "blocked_zone_publishes": "WAIT (setup valid, derivatives block)"}


def price_inputs():
    return {"missing_inputs": ["open interest (price/OI matrix, blocks, exhaustion)", "premium", "liquidations",
                               "predictedFundings (cross-venue)", "order book (action sizes; every plan is tagged THIN/BOOK_UNAVAILABLE)"],
            "missing_inputs_effect": "these readings run as WARMING_UP/NO_DATA exactly as live: OI-dependent blocks never fire, "
                                     "premium and cross-venue never downgrade, so backtest verdicts are at least as permissive as live"}


def deriv_inputs(c):
    n = c.execute("SELECT COUNT(*) FROM bt_panel").fetchone()[0] or 1
    share = lambda where: round(c.execute(f"SELECT COUNT(*) FROM bt_panel WHERE {where}").fetchone()[0] / n, 4)
    meta = {k: json.loads(v) for k, v in c.execute("SELECT k, v FROM bn.bn_meta WHERE k IN ('coverage','load')")}
    return {"missing_inputs": ["premium (no Hyperliquid premium history; never downgrades)", "liquidations (no history exists)",
                               "order book (action sizes; every plan is tagged THIN/BOOK_UNAVAILABLE)"],
            "missing_inputs_effect": "premium never downgrades, so verdicts stay at least as permissive as live on that one input",
            "derivatives_feed": {
                "source": "Binance USD-M history from backtest/binance/ (see manifest.json)",
                "open_interest": "Binance 15-min OI samples stand in for Hyperliquid OI snapshots (price/OI matrix, long/short "
                                 "blocks, exhaustion). Binance OI is usually larger than Hyperliquid OI; the matrix uses % changes "
                                 "so that cancels, but the liquidation flush threshold (share of OI) is measured against Binance OI.",
                "cross_venue": "last settled Binance funding <= 00:00 (live uses Binance's predicted next rate)",
                "funding_crowding": "Hyperliquid funding history, as live",
                "liquidations": "none: Binance publishes no USD-M liquidation history, so the liquidation-flush rule never fires",
                "long_short_and_cvd": "recorded as readings only: neither the live engine nor SPEC.md has a rule for them, "
                                      "so adding one here would be a new, untested rule",
                "no_binance_perp": "coins without a Binance OI print at 00:00 run price + Hyperliquid funding only",
                "coin_days_with": {"oi_matrix_ok": share("oi_state NOT IN ('WARMING_UP')"),
                                   "cross_venue_ok": share("cross_tag != 'NO_CEX_REFERENCE'"),
                                   "liquidations_ok": share("liq_status = 'OK'"),
                                   "cvd_reading": share("cvd_vs_px IS NOT NULL"),
                                   "long_short_reading": share("ls_global IS NOT NULL")},
                "binance_coverage": meta.get("coverage"), "binance_load": meta.get("load")}}


def diagnostics(c, iters):
    """Readings with no live rule, parameter-free splits only (no thresholds chosen here)."""
    out = {}
    rows = c.execute("SELECT day, oi_state, cvd_vs_px, cvd_24h, ls_global, fwd_24h, fwd_7d FROM bt_panel").fetchall()
    for hz, idx, blk in (("24h", 5, 1), ("7d", 6, 7)):
        cells = {}
        for d, ois, cv, delta, ls, *fw in rows:
            r = fw[idx - 5]
            if r is None or cv is None:
                continue
            cells.setdefault(f"cvd_{'up' if delta > 0 else 'down'}_{cv.lower()}", []).append((d, r))
        out.setdefault("cvd_vs_price", {})[hz] = {
            k: {"coin_days": len(v), "mean_fwd_long_return": round(sum(x for _, x in v) / len(v), 6),
                "ci90": block_ci(v, blk, iters)} for k, v in sorted(cells.items())}
        by_day = {}
        for d, ois, cv, delta, ls, *fw in rows:
            if fw[idx - 5] is not None and ls is not None:
                by_day.setdefault(d, []).append((ls, fw[idx - 5]))
        spreads = []
        for d, xs in by_day.items():
            if len(xs) >= 9:
                xs.sort()
                k = len(xs) // 3
                spreads.append((d, sum(r for _, r in xs[-k:]) / k - sum(r for _, r in xs[:k]) / k))
        out.setdefault("long_short_crowding", {})[hz] = {
            "definition": "each day: mean forward long return of the top third by Binance global long/short account ratio "
                          "minus the bottom third (negative = the most long-crowded coins did worse)",
            "days": len(spreads), "mean_daily_spread": round(sum(x for _, x in spreads) / len(spreads), 6) if spreads else None,
            "ci90": block_ci(spreads, blk, iters)}
    return out


if __name__ == "__main__":
    main()
