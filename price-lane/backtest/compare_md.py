#!/usr/bin/env python3
"""BACKTEST: price-only run vs the run with Binance derivatives inputs, side by side -> out/BACKTEST_COMPARE.md."""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
P = json.load(open(os.path.join(HERE, "out", "backtest_report.json")))
D = json.load(open(os.path.join(HERE, "out", "backtest_report_deriv.json")))


def pct(x):
    return "n/a" if x is None else f"{x * 100:+.2f}%"


def ci(c):
    return "n/a" if not c else f"[{c[0] * 100:+.2f}, {c[1] * 100:+.2f}]"


def row(rep, v, hz):
    for s in rep["stats"]:
        if s["verdict"] == v and s["tier"] == "ALL" and s["horizon"] == hz:
            return s
    return None


L = ["# BACKTEST — price-only vs price + Binance derivatives", "",
     "> BACKTEST, historical replay. Not the live track record. Same engine, same thresholds, no tuning.", "",
     f"Price-only run: {P['generated_at']}. Derivatives run: {D['generated_at']}. Period {D['period']['start']} to "
     f"{D['period']['end_exclusive']} (exclusive), daily at 00:00 UTC.", "",
     "Net of 0.045% taker each side and funding over the hold. AVOID/EXTENDED are scored as 'no long' (positive = the long "
     "they kept you out of lost money). Random = same coin, same treatment, every bar in the prior 90 days. "
     "CIs are 90% block bootstraps by publish day.", "",
     "| Verdict | Hz | Run | n | Mean net | 90% CI | Random | Edge vs random | 90% CI | WIN/LOSS/OPEN |",
     "|---|---|---|---|---|---|---|---|---|---|"]
for v in ("BUY_ZONE", "SHORT_ZONE", "AVOID", "EXTENDED"):
    for hz in ("24h", "7d"):
        for name, rep in (("price", P), ("+deriv", D)):
            s = row(rep, v, hz)
            if not s:
                L.append(f"| {v} | {hz} | {name} | 0 | | | | | | |")
                continue
            path = "" if isinstance(s["path"], str) else f"{s['path']['WIN']}/{s['path']['LOSS']}/{s['path']['OPEN']}"
            L.append(f"| {v} | {hz} | {name} | {s['n_episodes']} | {pct(s['mean_r_net'])} | {ci(s['mean_r_net_ci90'])} | "
                     f"{pct(s['baselines']['random_entry_mean_net'])} | {pct(s['edge_vs_random_net'])} | "
                     f"{ci(s['edge_vs_random_ci90'])} | {path} |")
L += ["", "## Same-day underperformance (label minus rest, forward long return)", "",
      "| Label | Hz | Run | Days | Mean daily spread | 90% CI |", "|---|---|---|---|---|---|"]
for lab in ("AVOID", "EXTENDED_DOWN", "EXTENDED", "BUY_ZONE", "SHORT_ZONE"):
    for hz in ("24h", "7d"):
        for name, rep in (("price", P), ("+deriv", D)):
            h = rep["headline_underperformance"].get(lab, {}).get(hz)
            if h:
                L.append(f"| {lab} | {hz} | {name} | {h['days']} | {pct(h['mean_daily_spread'])} | {ci(h['spread_ci90'])} |")
f = D.get("derivatives_feed", {})
L += ["", "## What the derivatives run had", "",
      f"- Share of coin-days with each input: {json.dumps(f.get('coin_days_with'))}",
      f"- Episodes: price {P['episode_counts']}; +deriv {D['episode_counts']}",
      f"- Open interest: {f.get('open_interest')}",
      f"- Cross-venue: {f.get('cross_venue')}",
      f"- Liquidations: {f.get('liquidations')}",
      f"- Long/short and CVD: {f.get('long_short_and_cvd')} (diagnostics in BACKTEST_REPORT_deriv.md)",
      f"- Still missing: {', '.join(D['missing_inputs'])}",
      "- Same caveats as the price-only run: survivorship (delisted perps missing), hyperp exclusion by today's status, "
      "4h paths before the 1h history starts, one evaluation a day."]
open(os.path.join(HERE, "out", "BACKTEST_COMPARE.md"), "w").write("\n".join(L) + "\n")
print("written")
