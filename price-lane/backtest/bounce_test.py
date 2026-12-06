#!/usr/bin/env python3
"""BACKTEST: "healthy bounce" BUY_ZONE (pre-set rule, no tuning), next to the other long variants, then the pre-set decision.

Rule (src/derivs.py "HB"): the low of the last deriv_hb_low_days was set within the last deriv_hb_v_days (the V), price
RISING(short window) off it, OI FALLING(short), spot CVD RISING(short), none of B1-B3 firing.
Plan (src/decide.py bounce_plan): entry at the 1h close, stop below the V low, t1 = 20d high, t2 = entry + 3 ATRd, same
R:R / max-stop gate as every zone, plus the minimum target move.

Two cadences:
  hourly = what live does (the layer evaluates every 1h close); one episode per coin per V window (no new entry for
           deriv_hb_v_days after one); prices = Binance perp 1h bars (complete all year), funding = Hyperliquid.
  daily  = only the 00:00 UTC close, like the replays of the other variants.
Scoring as everywhere: net of taker fees both sides and funding; WIN = t1 before the stop on 1h bars (a bar touching
both = LOSS); edge vs random = same coin, long, every 1h bar in the prior 90 days; 90% CIs by day-block bootstrap.

Decision (pre-set by the user): if the hourly variant's pooled edge vs random has a 90% CI above zero at BOTH 24h and
7d, publish healthy-bounce as the only long type (long_mode = "bounce"); otherwise longs stay WAIT (long_mode = "off").
The config switch is applied by this job; the report says which.
"""
import bisect, json, os, sqlite3, sys, time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, HERE)
import derivs, decide, engine
from store import closed_bars, kv_get, DAY, HOUR
from replay import block_ci, Prices, BT, FEE

CFG_PATH = os.path.join(ROOT, "config.local.json")
CFG = json.load(open(CFG_PATH))
T = dict(CFG["thresholds"])
HZ = {"24h": DAY, "7d": 7 * DAY}
GROUPS = (("BTC/ETH/SOL", lambda c: c in ("BTC", "ETH", "SOL")), ("rest", lambda c: c not in ("BTC", "ETH", "SOL")),
          ("pooled", lambda c: True))
IT = BT["bootstrap_iters"]
OUT_MD = os.path.join(HERE, "out", "BACKTEST_BOUNCE.md")
OUT_JS = os.path.join(HERE, "out", "backtest_bounce.json")


def log(*a):
    print(datetime.now(timezone.utc).strftime("%H:%M:%S"), *a, flush=True)


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")


class BnPx:
    """Binance perp 1h bars for scoring (bar open time ts; price at t = open of the bar starting at t)."""

    def __init__(self, bn, coin):
        r = bn.execute("SELECT ts, o, h, l, c FROM bn_k1h WHERE coin=? ORDER BY ts", (coin,)).fetchall()
        self.b, self.t = r, [x[0] for x in r]
        self.op = {x[0]: x[1] for x in r}

    def at(self, t):
        return self.op.get(t)

    def path(self, a, b):
        return self.b[bisect.bisect_left(self.t, a):bisect.bisect_left(self.t, b)]


def random_long(bp, P, pub, h):
    xs = []
    for t in range(pub - 90 * DAY, pub - h + 1, HOUR):
        p0, p1 = bp.at(t), bp.at(t + h)
        if p0 and p1:
            xs.append(p1 / p0 - 1 - 2 * FEE - P.funding(t, t + h))
    return sum(xs) / len(xs) if xs else None


def score(coin, pub, ref, Pl, bp, P, per_end):
    out = {}
    for hz, h in HZ.items():
        if pub + h > per_end:
            continue
        p1 = bp.at(pub + h)
        if not p1:
            continue
        ret = p1 / ref - 1
        net = ret - 2 * FEE - P.funding(pub, pub + h)
        outcome = "OPEN"
        for _, o, hi, lo, c in bp.path(pub, pub + h):
            if lo <= Pl["inv"]:
                outcome = "LOSS"
                break
            if hi >= Pl["t1"]:
                outcome = "WIN"
                break
        rnd = random_long(bp, P, pub, h)
        out[hz] = {"net": net, "rand": rnd, "outcome": outcome}
    return out


def stats(rows, blk):
    if not rows:
        return None
    edge = [(d, r["net"] - r["rand"]) for d, r in rows if r["rand"] is not None]
    outs = [r["outcome"] for _, r in rows]
    return {"n": len(rows), "mean_net": sum(r["net"] for _, r in rows) / len(rows),
            "mean_net_ci90": block_ci([(d, r["net"]) for d, r in rows], blk, IT),
            "edge": sum(e for _, e in edge) / len(edge) if edge else None, "edge_ci90": block_ci(edge, blk, IT),
            "win": outs.count("WIN"), "loss": outs.count("LOSS"), "open": outs.count("OPEN"),
            "stop_rate": outs.count("LOSS") / len(outs)}


def other_variants():
    """BUY_ZONE from the existing replays (daily, HL prices), same columns."""
    out = {}
    for name, db in (("trend pullback, price-only", "bt.sqlite"), ("trend pullback, live rules", "bt_deriv.sqlite"),
                     ("trend pullback + B1-B3", "bt_b13.sqlite"), ("trend pullback, full derivatives layer", "bt_full.sqlite")):
        p = os.path.join(HERE, "data", db)
        if not os.path.exists(p):
            continue
        c = sqlite3.connect(p)
        rows = c.execute("""SELECT e.coin, e.published_ms, s.horizon, s.r_net, s.rand_net, s.outcome FROM bt_scores s
                            JOIN bt_episodes e ON e.id = s.episode_id WHERE e.label = 'BUY_ZONE'""").fetchall()
        out[name] = {g: {hz: stats([(r[1], {"net": r[3], "rand": r[4], "outcome": r[5]}) for r in rows
                                    if r[2] == hz and f(r[0])], 1 if hz == "24h" else 7) for hz in HZ} for g, f in GROUPS}
    return out


def main():
    t0 = time.time()
    bt = sqlite3.connect(os.path.join(HERE, "data", "bt.sqlite"))
    bn = sqlite3.connect(os.path.join(HERE, "data", "bn.sqlite"))
    per = kv_get(bt, "period")
    uni = {int(k): set(v) for k, v in kv_get(bt, "universe").items()}
    union = kv_get(bt, "union")
    have = {r[0] for r in bn.execute("SELECT DISTINCT coin FROM bn_k1h")}
    eps = {"hourly": [], "daily": []}
    cnt = {"hb_true_hours": 0, "hb_unknown_hours": 0, "gate_fail": 0, "coins_without_binance_perp": sorted(set(union) - have)}
    for i, coin in enumerate(union):
        if coin not in have:
            continue
        H = derivs.Hourly(bn, coin, per["start"] - 130 * DAY, per["end"], T)
        want = {t for t in H.ts if t >= per["start"] and coin in uni.get(t - t % DAY, ())}
        res = derivs.run(H, T, want)
        bp = BnPx(bn, coin)
        P = Prices(bt, coin)
        last = {"hourly": None, "daily": None}
        for t in sorted(res):
            r = res[t]
            hb = r["rules"]["HB"]
            if hb is None:
                cnt["hb_unknown_hours"] += 1
                continue
            if hb is not True:
                continue
            cnt["hb_true_hours"] += 1
            d1 = closed_bars(bt, coin, "1d", t, 60)
            b4 = closed_bars(bt, coin, "4h", t, 100)
            if len(d1) < 20 or len(b4) < 15:
                continue
            atrd = engine.wilder_atr(d1[-T["atr_seed_days"]:], T["atr_period"])
            atr4 = engine.wilder_atr(b4, T["atr_period"])
            hi20 = max(k["h"] for k in d1[-20:])
            ref = bp.at(t)
            if not ref or not atrd:
                continue
            Pl = decide.bounce_plan(ref, r["vlow"], r["px"], r["atr1h"], atrd, atr4, hi20, T)
            if not Pl["ok"]:
                cnt["gate_fail"] += 1
                continue
            for cad in ("hourly", "daily"):
                if cad == "daily" and t % DAY:
                    continue
                if last[cad] is not None and t - last[cad] < T["deriv_hb_v_days"] * DAY:
                    continue
                last[cad] = t
                eps[cad].append({"coin": coin, "t": t, "ref": ref, "inv": Pl["inv"], "t1": Pl["t1"], "stop_pct": Pl["stop"],
                                 "scores": score(coin, t, ref, Pl, bp, P, per["end"])})
        log(f"{i + 1}/{len(union)} {coin}: hourly {len(eps['hourly'])}, daily {len(eps['daily'])} episodes")
    res_b = {}
    for cad, E in eps.items():
        res_b[cad] = {g: {hz: stats([(e["t"], e["scores"][hz]) for e in E if hz in e["scores"] and f(e["coin"])],
                                    1 if hz == "24h" else 7) for hz in HZ} for g, f in GROUPS}
    others = other_variants()
    pooled = res_b["hourly"]["pooled"]
    passed = all(pooled[hz] and pooled[hz]["edge_ci90"] and pooled[hz]["edge_ci90"][0] > 0 for hz in HZ)
    decision = "bounce" if passed else "off"

    # ---- apply the pre-set decision to the live config (atomic write; previous value kept in the report)
    cfg = json.load(open(CFG_PATH))
    before = cfg["thresholds"].get("long_mode", "trend")
    cfg["thresholds"]["long_mode"] = decision
    tmp = CFG_PATH + ".tmp"
    json.dump(cfg, open(tmp, "w"), indent=1)
    os.replace(tmp, CFG_PATH)
    log(f"decision: long_mode {before} -> {decision}")

    rep = {"label": "BACKTEST — healthy-bounce long rule (pre-set, no tuning); not the live track record",
           "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "period": {"start": iso(per["start"]), "end_exclusive": iso(per["end"])},
           "rule": {"v_days": T["deriv_hb_v_days"], "low_days": T["deriv_hb_low_days"], "window_bars": T["deriv_l_short"]},
           "counts": cnt, "bounce": res_b, "other_long_variants": others,
           "decision_rule": "publish healthy-bounce as the only long type if the hourly variant's pooled edge vs random has a "
                            "90% CI above zero at both 24h and 7d; otherwise longs stay WAIT",
           "decision": {"passed": passed, "long_mode_before": before, "long_mode_after": decision,
                        "applied_to": "config.local.json (live lane picks it up on its next 15-min pass)"},
           "episodes": {cad: [{k: v for k, v in e.items() if k != "scores"} | {"scores": e["scores"]} for e in E]
                        for cad, E in eps.items()},
           "runtime_s": round(time.time() - t0)}
    json.dump(rep, open(OUT_JS, "w"), indent=1, default=str)

    def pct(x):
        return "n/a" if x is None else f"{x * 100:+.2f}%"

    def ci(c):
        return "n/a" if not c else f"[{c[0] * 100:+.2f}, {c[1] * 100:+.2f}]"

    L = ["# BACKTEST — healthy-bounce long vs the other long variants", "",
         "> BACKTEST, historical replay, not the live track record. Rule and thresholds set before the run; nothing tuned.", "",
         f"Period {iso(per['start'])} to {iso(per['end'])} UTC. Rule: the {T['deriv_hb_low_days']}-day low was set within the "
         f"last {T['deriv_hb_v_days']} days (the V), price RISING({T['deriv_l_short']}) off it, OI FALLING({T['deriv_l_short']}), "
         f"spot CVD RISING({T['deriv_l_short']}), none of B1-B3. Stop below the V low (V low - swing buffer, never inside "
         "the ATR(14,1h) floor); t1 = 20d high, must be at least the minimum target move away; same R:R / max-stop gate.", "",
         "Net of taker fees both sides and funding over the hold. Edge = mean net minus random entry (same coin, long, every "
         "hour of the prior 90 days). Stop rate = share of episodes whose stop was hit before t1 within the horizon. "
         "90% CIs: block bootstrap by publish day (1-day blocks at 24h, 7-day at 7d).", "",
         "| Variant | Group | n | 24h edge | 90% CI | 7d edge | 90% CI | 24h stop rate | 7d stop rate | 7d WIN/LOSS/OPEN |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    rows = [(f"healthy bounce, hourly (live cadence)", res_b["hourly"]), (f"healthy bounce, daily 00:00", res_b["daily"])]
    rows += list(others.items())
    for name, R in rows:
        for g, _ in GROUPS:
            a, b = R[g]["24h"], R[g]["7d"]
            if not a and not b:
                L.append(f"| {name} | {g} | 0 | | | | | | | |")
                continue
            n = (b or a)["n"]
            L.append(f"| {name} | {g} | {n} | {pct(a and a['edge'])} | {ci(a and a['edge_ci90'])} | {pct(b and b['edge'])} | "
                     f"{ci(b and b['edge_ci90'])} | {(a['stop_rate'] * 100 if a else 0):.0f}% | "
                     f"{(b['stop_rate'] * 100 if b else 0):.0f}% | {b['win'] if b else ''}/{b['loss'] if b else ''}/{b['open'] if b else ''} |")
    L += ["", "## Decision (pre-set)", "",
          f"- Rule: {rep['decision_rule']}.",
          f"- Hourly pooled: 24h edge {pct(pooled['24h'] and pooled['24h']['edge'])} {ci(pooled['24h'] and pooled['24h']['edge_ci90'])}, "
          f"7d edge {pct(pooled['7d'] and pooled['7d']['edge'])} {ci(pooled['7d'] and pooled['7d']['edge_ci90'])}.",
          f"- Result: **{'PASS: healthy bounce is now the only long type' if passed else 'FAIL: longs stay WAIT'}** "
          f"(config long_mode {before} -> {decision}; the live lane applies it on its next 15-min pass).", "",
          "## Counts and caveats", "",
          f"- Rule-true hours: {cnt['hb_true_hours']}; hours where the rule was UNKNOWN (an input missing): {cnt['hb_unknown_hours']}; "
          f"rule-true hours that failed the stop/target gate: {cnt['gate_fail']}.",
          f"- Coins without a Binance perp (rule inert): {', '.join(cnt['coins_without_binance_perp'])}.",
          "- One episode per coin per V window (no new entry within the V-window length of the previous one).",
          "- Healthy-bounce episodes are priced on Binance perp 1h bars (complete all year); the trend-pullback variants were "
          "replayed daily on Hyperliquid prices (4h paths before 2026-05-11). Funding is Hyperliquid's in both.",
          "- OI / long-short history starts 2025-12-05 and needs 30 days of z history, so OI-based rules (this one included) "
          "cannot fire before early January 2026. Liquidation and premium history do not exist.",
          "- Survivorship: perps delisted on Hyperliquid are missing. Hyperp exclusion uses today's status."]
    open(OUT_MD, "w").write("\n".join(L) + "\n")
    log(f"report written: {OUT_MD}, {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
