#!/usr/bin/env python3
"""BACKTEST: section-12 derivatives layer vs the price-only and live-rules runs, per coin group (BTC/ETH/SOL vs the rest)
and pooled. Reads the run databases directly. Usage: compare_layer.py step1|full  -> out/BACKTEST_LAYER_<step>.md"""
import json, os, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from replay import block_ci, BT  # same bootstrap as the reports

STEP = sys.argv[1] if len(sys.argv) > 1 else "full"
RUNS = [("price-only", "bt.sqlite"), ("live rules", "bt_deriv.sqlite"), ("+B1-B3", "bt_b13.sqlite")]
if STEP == "full":
    RUNS.append(("full spec", "bt_full.sqlite"))
VERDICTS = ("BUY_ZONE",) if STEP == "step1" else ("BUY_ZONE", "SHORT_ZONE", "AVOID", "EXTENDED")
GROUPS = (("BTC/ETH/SOL", lambda c: c in ("BTC", "ETH", "SOL")), ("rest", lambda c: c not in ("BTC", "ETH", "SOL")),
          ("pooled", lambda c: True))
IT = BT["bootstrap_iters"]


def pct(x):
    return "n/a" if x is None else f"{x * 100:+.2f}%"


def ci(c):
    return "n/a" if not c else f"[{c[0] * 100:+.2f}, {c[1] * 100:+.2f}]"


def load(db):
    c = sqlite3.connect(os.path.join(HERE, "data", db))
    cols = [r[1] for r in c.execute("PRAGMA table_info(bt_scores)")]
    extra = ", s.r_ckpt, s.ckpt_exit, e.size, e.dverdict" if "r_ckpt" in cols else ", NULL, NULL, 1.0, NULL"
    return c.execute(f"""SELECT e.coin, e.label, e.published_ms, s.horizon, s.r_net, s.rand_net, s.outcome{extra}
                         FROM bt_scores s JOIN bt_episodes e ON e.id = s.episode_id""").fetchall()


def stats(rows, blk):
    if not rows:
        return None
    rn = [r[4] for r in rows]
    edge = [(r[2], r[4] - r[5]) for r in rows if r[5] is not None]
    outs = [r[6] for r in rows if r[6]]
    sz = [(r[9] if r[9] is not None else 1.0) for r in rows]
    ck = [r[7] for r in rows if r[7] is not None]
    return {"n": len(rows), "mean": sum(rn) / len(rn), "ci": block_ci([(r[2], r[4]) for r in rows], blk, IT),
            "rand": sum(r[5] for r in rows if r[5] is not None) / len(edge) if edge else None,
            "edge": sum(e for _, e in edge) / len(edge) if edge else None, "edge_ci": block_ci(edge, blk, IT),
            "wlo": "/".join(str(outs.count(k)) for k in ("WIN", "LOSS", "OPEN")) if outs else "",
            "sized": sum(s * r for s, r in zip(sz, rn)) / sum(sz) if sum(sz) else None,
            "ckpt": sum(ck) / len(ck) if ck else None, "ckpt_n": sum(1 for r in rows if r[8] == 1)}


data = {name: load(db) for name, db in RUNS if os.path.exists(os.path.join(HERE, "data", db))}
L = [f"# BACKTEST — derivatives layer (SPEC section 12), {'step 1: BUY_ZONE with B1-B3 blocks only' if STEP == 'step1' else 'full spec'}",
     "", "> BACKTEST, historical replay, not the live track record. Same engine and thresholds as live; the layer's rules were "
         "fixed in advance and not tuned here. Net of 0.045% taker each side and funding over the hold. 90% CIs: block "
         "bootstrap by publish day (1-day blocks at 24h, 7-day blocks at 7d). Random = same coin, same treatment, every bar "
         "in the prior 90 days.", "",
     "Runs: price-only (no derivatives inputs), live rules (live engine fed Binance OI + cross-venue funding), "
     "+B1-B3 (live rules + BUY_ZONE blocks B1-B3)" + (", full spec (all of section 12)" if STEP == "full" else "") + ".", ""]
for v in VERDICTS:
    for hz, blk in (("24h", 1), ("7d", 7)):
        L += [f"## {v} {hz}", "",
              "| Group | Run | n | Mean net | 90% CI | Random | Edge vs random | 90% CI | WIN/LOSS/OPEN |"
              + (" Size-weighted net | With 4h exit review (exits) |" if STEP == "full" else ""),
              "|---|---|---|---|---|---|---|---|---|" + ("---|---|" if STEP == "full" else "")]
        for g, f in GROUPS:
            for name, rows in data.items():
                s = stats([r for r in rows if r[1] == v and r[3] == hz and f(r[0])], blk)
                if not s:
                    L.append(f"| {g} | {name} | 0 | | | | | | |" + (" | |" if STEP == "full" else ""))
                    continue
                line = (f"| {g} | {name} | {s['n']} | {pct(s['mean'])} | {ci(s['ci'])} | {pct(s['rand'])} | {pct(s['edge'])} | "
                        f"{ci(s['edge_ci'])} | {s['wlo']} |")
                if STEP == "full":
                    line += (f" {pct(s['sized'])} | {pct(s['ckpt'])} ({s['ckpt_n']}) |" if name == "full spec" else " | |")
                L.append(line)
        L.append("")
if STEP == "full" and "full spec" in data:
    L += ["## Full spec: confirmed vs plain zones (pooled)", "",
          "| Verdict | Layer verdict | Hz | n | Mean net | 90% CI | Edge vs random | 90% CI | WIN/LOSS/OPEN |", "|---|---|---|---|---|---|---|---|---|"]
    for v in ("BUY_ZONE", "SHORT_ZONE"):
        for dv in ("confirmed", "plain", "inert"):
            for hz, blk in (("24h", 1), ("7d", 7)):
                s = stats([r for r in data["full spec"] if r[1] == v and r[3] == hz and r[10] == dv], blk)
                if s:
                    L.append(f"| {v} | {dv} | {hz} | {s['n']} | {pct(s['mean'])} | {ci(s['ci'])} | {pct(s['edge'])} | "
                             f"{ci(s['edge_ci'])} | {s['wlo']} |")
    L.append("")
for name, db in RUNS[2:]:
    rp = os.path.join(HERE, "out", f"backtest_report_{db[3:-7]}.json")
    if os.path.exists(rp):
        li = json.load(open(rp)).get("derivatives_layer", {})
        L += [f"## Layer coverage and UNKNOWN counts ({name})", "",
              f"- Zone-candidate coin-days by layer verdict: {json.dumps(li.get('zone_candidate_days_by_layer_verdict'))}",
              f"- Zone episodes by layer verdict: {json.dumps(li.get('episodes_by_layer_verdict'))}",
              f"- Coins with a Binance perp: {li.get('coins_with_binance_perp')}; without (layer inert): "
              f"{', '.join(li.get('coins_without_binance_perp') or [])}",
              f"- {li.get('unknown_rule')}", f"- {li.get('short_zone_reading')}" if STEP == "full" else "",
              f"- {li.get('target_reading')}" if STEP == "full" else "", ""]
L += ["## Caveats", "",
      "- Liquidation history does not exist, so that rule is inert in every run. Premium history does not exist either.",
      "- Survivorship: perps delisted on Hyperliquid are missing. Hyperp exclusion uses today's status.",
      "- One evaluation a day at 00:00 UTC (the 23:00 bar's close); live evaluates every hour. Price paths use Hyperliquid 4h "
      "bars before 2026-05-11 (1h after).",
      "- BTC/ETH/SOL samples are small; their intervals are wide."]
open(os.path.join(HERE, "out", f"BACKTEST_LAYER_{STEP}.md"), "w").write("\n".join(x for x in L if x is not None) + "\n")
print("written")
