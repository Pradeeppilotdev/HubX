#!/usr/bin/env python3
"""Render backtest/out/backtest_report.json as BACKTEST_REPORT.md (labelled BACKTEST throughout)."""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SUF = "_" + sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in ("deriv", "b13", "full") else ""
r = json.load(open(os.path.join(HERE, "out", f"backtest_report{SUF}.json")))


def pct(x, d=2):
    return "n/a" if x is None else f"{x * 100:+.{d}f}%"


def ci(c):
    return "n/a (too few blocks)" if not c else f"[{c[0] * 100:+.2f}%, {c[1] * 100:+.2f}%]"


L = [f"# BACKTEST — price lane historical replay" + ({"_deriv": " (with Binance derivatives)", "_b13": " (live rules + B1-B3 blocks)", "_full": " (full derivatives layer, section 12)"}.get(SUF, "")), "",
     f"> {r['label']}. Generated {r['generated_at']}. Not part of the live track record (out/track_record.json).", "",
     f"**Period:** {r['period']['start']} to {r['period']['end_exclusive']} (exclusive), {r['period']['eval_days']} daily evaluations "
     f"({r['period']['evaluation']}).  ",
     f"**Engine:** {r['engine']}.", "",
     "## Headline: did AVOID / EXTENDED_DOWN coins underperform?", "",
     "Cross-sectional, same days: forward LONG return of coins carrying the label vs every other coin in that day's universe "
     "(labels as published after hysteresis). Spread = labelled minus rest; negative = labelled coins did worse.", "",
     "| Label | Horizon | Days | Coin-days | Labelled mean | Rest mean | Mean daily spread | 90% CI | Days labelled worse |",
     "|---|---|---|---|---|---|---|---|---|"]
for lab in ("AVOID", "EXTENDED_DOWN", "EXTENDED", "BUY_ZONE", "SHORT_ZONE", "WAIT"):
    for hz, h in r["headline_underperformance"].get(lab, {}).items():
        L.append(f"| {lab} | {hz} | {h['days']} | {h['coin_days_labelled']} | {pct(h['mean_fwd_long_return_labelled'])} | "
                 f"{pct(h['mean_fwd_long_return_rest'])} | {pct(h['mean_daily_spread'])} | {ci(h['spread_ci90'])} | "
                 f"{h['share_of_days_labelled_worse'] * 100:.0f}% |")
L += ["", "## Per-episode scores (SPEC section 9, net of fees and funding)", "",
      "AVOID/EXTENDED are scored as 'no long', EXTENDED_DOWN as 'no short': net r is minus the net return of the avoided position, "
      "so positive = the call was right after costs.", "",
      "| Verdict | Tier | Hz | n | Hit (net) | Mean r gross | Mean r net | 90% CI | Random entry | Buy & hold | Edge vs random | 90% CI | WIN/LOSS/OPEN | MFE/MAE (ATR) |",
      "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
for s in r["stats"]:
    path = s["path"] if isinstance(s["path"], str) else f"{s['path']['WIN']}/{s['path']['LOSS']}/{s['path']['OPEN']}"
    path = "n/a" if isinstance(s["path"], str) else path
    mm = f"{s['mean_mfe_atr']:.2f}/{s['mean_mae_atr']:.2f}" if s["mean_mfe_atr"] is not None else "n/a"
    L.append(f"| {s['verdict']} | {s['tier']} | {s['horizon']} | {s['n_episodes']} | {s['hit_rate_net'] * 100:.0f}% | "
             f"{pct(s['mean_r_gross'])} | {pct(s['mean_r_net'])} | {ci(s['mean_r_net_ci90'])} | "
             f"{pct(s['baselines']['random_entry_mean_net'])} | {pct(s['baselines']['buy_and_hold_mean_net'])} | "
             f"{pct(s['edge_vs_random_net'])} | {ci(s['edge_vs_random_ci90'])} | {path} | {mm} |")
L += ["", f"Episodes by verdict: {r['episode_counts']}  ", f"Coin-days by verdict: {r['coin_days_by_label']}", "",
      "## What this backtest cannot see (read before trusting any number)", "",
      f"- **Survivorship:** {r['universe']['survivorship']}",
      f"- **Universe:** {r['universe']['rule']}; {r['universe']['coins_ever_in_universe']} coins were in it at least once. "
      f"Excluded: {r['universe']['excluded']}.",
      f"- **No history for:** {', '.join(r['missing_inputs'])}. {r['missing_inputs_effect']}.",
      f"- **Funding:** used (hourly history exists). Costs: taker {r['costs']['taker_fee_each_side'] * 100:.3f}% each side; {r['costs']['funding']}.",
      f"- **Resolution:** 1h bars from {r['data_resolution']['1h_bars_from']}. {r['data_resolution']['note']}",
      f"- **Cadence:** {r['hysteresis_note']}.",
      f"- **Scoring:** {r['scoring']}.",
      "- **Overlap:** 7d windows from consecutive days overlap, so 7d intervals use 7-day blocks; treat them as optimistic all the same.",
      *([f"- **Derivatives feed:** {json.dumps({k: v for k, v in r['derivatives_feed'].items() if k not in ('binance_coverage', 'binance_load')})}"]
        if "derivatives_feed" in r else []),
      "- **No tuning:** thresholds are the live config, set before this replay ran. Nothing was adjusted after seeing results."]
if "reading_only_diagnostics" in r:
    dg = r["reading_only_diagnostics"]
    L += ["", "## Readings with no live rule (diagnostic only, verdicts unaffected)", "",
          "CVD = Binance taker-buy minus taker-sell volume over the 24h before 00:00, compared with the price move over the same bars.", "",
          "| Horizon | Cell | Coin-days | Mean fwd long return | 90% CI |", "|---|---|---|---|---|"]
    for hz, cells in dg["cvd_vs_price"].items():
        for k, v in cells.items():
            L.append(f"| {hz} | {k} | {v['coin_days']} | {pct(v['mean_fwd_long_return'])} | {ci(v['ci90'])} |")
    L += ["", "Long/short crowding: " + dg["long_short_crowding"]["24h"]["definition"] + ".", "",
          "| Horizon | Days | Mean daily spread | 90% CI |", "|---|---|---|---|"]
    for hz, v in dg["long_short_crowding"].items():
        L.append(f"| {hz} | {v['days']} | {pct(v['mean_daily_spread'])} | {ci(v['ci90'])} |")
open(os.path.join(HERE, "out", f"BACKTEST_REPORT{SUF}.md"), "w").write("\n".join(L) + "\n")
print("written")
