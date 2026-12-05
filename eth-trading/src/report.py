"""Generate REPORT.md from the live database + out/*.json: python3 src/report.py"""
import json, os
from collections import Counter
from datetime import datetime, timezone
from common import DB_PATH, ROOT, db
import readings

conn = db()
q = lambda s, *a: conn.execute(s, a).fetchall()
one = lambda s, *a: conn.execute(s, a).fetchone()[0]
pct = lambda v: "—" if v is None else f"{v * 100:+.1f}%"
money = lambda v: "—" if v is None else (f"${v / 1e6:,.1f}M" if v >= 1e6 else f"${v:,.0f}")
f2 = lambda v: "—" if v is None else f"{v:.2f}"
short = lambda a: f"`{a[:6]}…{a[-4:]}`" if a else "—"
utc = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M") if t else "—"
OUT = os.path.join(ROOT, "out")


def load(name):
    p = os.path.join(OUT, name)
    return json.load(open(p)) if os.path.exists(p) else None


V = load("verdicts.json") or {"verdicts": [], "board": None}
LB = load("leaderboards.json") or {}
L = []
w = L.append
w("# eth-trading — pot discovery + signals (Uniswap v2/v3/v4, PancakeSwap v3)\n")
w(f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC from `data/eth.db` ({os.path.getsize(DB_PATH) / 1e6:.1f} MB) "
  f"and `out/`. Ethereum mainnet, read-only, no wallets. Verdicts refresh every 2 minutes in `out/verdicts.json`.\n")

# ---------------- pot ----------------
run = q("SELECT * FROM gmgn_runs WHERE status='ok' ORDER BY id DESC LIMIT 1")
run = run[0] if run else None
n_pot = one("SELECT count(*) FROM pot WHERE kind='pot' AND status='active'")
n_unt = one("SELECT count(*) FROM pot WHERE kind='pot' AND status='untrusted'")
w("## Pot\n")
if run:
    w(f"- **Size: {n_pot} active** (+{n_unt} held as untrusted for diagnosis). The target is 150, the soft minimum 100 and the hard maximum 200.")
    w(f"- **Sources.** GMGN `/v1/market/rank` run {run['id']} at {run['ts'][:16].replace('T', ' ')} UTC made "
      f"{run['calls_ok']}/{run['calls_ok'] + run['calls_failed']} ranking calls (5m/1h/6h/24h × volume/swaps/price change, "
      f"top 100 each, filter `{run['filters']}`), giving **{run['tokens']} unique tokens** with full provenance in `gmgn_obs`. "
      "GMGN only nominates tokens. Each pool is proven on-chain through the approved factories "
      "(Uniswap v2, Uniswap v3 at 100/500/3000/10000, PancakeSwap v3 at 100/500/2500/10000) against WETH, USDC, USDT and DAI, "
      "with `factory()` and `token0()` checked on the pool itself. Uniswap v4 pools come from the singleton PoolManager's "
      "`Initialize` events (native ETH also counts as a quote): the PoolId must hash from its own key "
      "(currency0, currency1, fee, tickSpacing, hooks) and the canonical StateView must return live state for it.")
    venues = q("""SELECT e.protocol, count(*) FROM pot p JOIN pool_epochs e USING(epoch_id) WHERE p.kind='pot' AND p.status='active' GROUP BY 1""")
    w("- **Authoritative pools by venue:** " + ", ".join(f"{r[0]} {r[1]}" for r in venues) + ".")
    lanes = q("SELECT lane, count(*) FROM pot WHERE kind='pot' AND status='active' GROUP BY 1")
    w("- **Lanes:** " + ", ".join(f"{r[0]} {r[1]}" for r in lanes) + f". Fresh-pool factory events seen: "
      f"{one('SELECT count(*) FROM fresh_pools')} (scanned from PairCreated/PoolCreated). Only pools whose token is also in "
      "the current GMGN set, and that are its first credible liquid WETH/stable market, can enter the Fresh lane.")
    sec = dict(q("SELECT status, count(*) FROM security_cache GROUP BY 1"))
    w(f"- **GoPlus security** (12h cache): PASS {sec.get('PASS', 0)}, FAIL {sec.get('FAIL', 0)}, UNRESOLVED {sec.get('UNRESOLVED', 0)}. "
      "An UNRESOLVED token keeps its normal verdict with security 'pending' and 'security check pending' in the reason; only a FAIL makes it UNTRUSTED. Missing honeypot / sell-tax fields come from honeypot.is.")
    n_idx = one("SELECT count(*) FROM v4_pools")
    n_hook = one("SELECT count(*) FROM v4_pools WHERE hooks != '0x' || substr('0000000000000000000000000000000000000000', 1, 40)")
    v4_pot = q("""SELECT v.hooks FROM pot p JOIN pool_epochs e USING(epoch_id) JOIN v4_pools v ON v.pool_id = e.pool
                  WHERE p.status='active'""")
    hooked = sum(1 for r in v4_pot if int(r[0], 16))
    w(f"- **Uniswap v4:** {n_idx:,} indexed pools with an approved quote side ({n_hook:,} with a hook). In the pot, "
      f"{len(v4_pot)} tokens use a v4 authoritative pool, {hooked} of them with a custom hook. A hooked pool is chosen "
      "only when the token has no usable hook-free pool, and its verdict is UNTRUSTED (\"custom hook\"): hook code is "
      "unknown, so it fails closed.")
    peg = conn.execute("SELECT v FROM kv WHERE k='pegged_grouped'").fetchone()
    peg = json.loads(peg[0]) if peg else {}
    w(f"- **Majors (benchmarks, outside the count):** " + ", ".join(
        f"{r['group_name']}={r['symbol']} ({r['protocol']} vs {r['quote_symbol']})" for r in q(
            "SELECT p.group_name, p.symbol, e.protocol, e.quote_symbol FROM pot p JOIN pool_epochs e USING(epoch_id) WHERE p.kind='major'"))
      + f". Pegged/wrapped copies grouped under their underlying this run: "
      + (", ".join(f"{v[1]}→{v[0]}" for v in peg.values()) or "none") + ".\n")

    w(f"### Picker (run {run['id']})\n")
    pr = q("SELECT lane, passed, count(*) n FROM picker_results WHERE run_id=? GROUP BY 1,2", run["id"])
    tot = sum(r["n"] for r in pr)
    passed = sum(r["n"] for r in pr if r["passed"])
    w(f"{passed} of {tot} candidates pass and {tot - passed} fail. " + ", ".join(
        f"{r['lane']} {'pass' if r['passed'] else 'fail'} {r['n']}" for r in pr) + ".\n")
    cnt = Counter()
    for (fr,) in q("SELECT fail_reasons FROM picker_results WHERE run_id=? AND passed=0", run["id"]):
        for x in fr.split("; "):
            cnt[x.split(":")[0].split(" (")[0]] += 1
    w("| Fail reason | Tokens |")
    w("|---|---|")
    for k, n in cnt.most_common():
        w(f"| {k} | {n} |")
    w("\nGates (original Petty Larceny Picker): Normal requires authoritative liquidity ≥ $5k, ≥ 100 transactions in 24h, "
      "a usable price and a valid approved authoritative pool. Fresh requires pool age > 20 min, ≥ 50 transactions and liquidity ≥ $3k. "
      "No volume floor in either lane. GoPlus security and factory pool-authority checks apply to both. Liquidity is the "
      "authoritative pool's on-chain reserves. Transactions are 24h Swap events summed over the token's measured approved pools "
      "(Uniswap counted exactly up to 200 per pool via the subgraph, PancakeSwap via eth_getLogs).\n")
    if n_pot < 100:
        w(f"> **The pot is below the soft minimum ({n_pot} < 100).** It is reported at its true size, not padded.\n")
    ev = q("SELECT event, count(*) FROM pot_events GROUP BY 1")
    w("Rotation events so far: " + (", ".join(f"{r[0]} {r[1]}" for r in ev) or "none") + ". "
      "Rules: entrants must beat the weakest removable incumbent by ×1.25 + 0.25 in GMGN score, minimum residence is 2.5h, "
      "and removal is immediate for honeypot/sell failure, an invalid pool, an unusable price or a liquidity collapse "
      "(< 25% of entry). Normal removal happens after 3 runs absent from GMGN, 6h without meaningful swaps or 2 liquidity failures.\n")

# ---------------- verdicts ----------------
vs = V["verdicts"]
w(f"## Current verdicts ({V.get('generated_at', '—')})\n")
lab = Counter(v["label"] for v in vs)
w("Labels: " + ", ".join(f"**{k}** {n}" for k, n in lab.most_common()) + ".")
if V.get("board"):
    w(f"\n**Board: {V['board']['label']}.** {V['board']['reason']}.\n")
order = {"HOT": 0, "HOT_STRETCHED": 1, "COOLING": 2, "COOLED": 3, "WAIT": 4, "NO_DATA": 5, "UNTRUSTED": 6}
w("\n| Token | Kind | Label | Reason | H (wake) | Cont. | Exh. | Ext. | Fade | Pace | BJ | LD | Perp 1h | Funding |")
w("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
for v in sorted(vs, key=lambda v: (order.get(v["label"], 9), v["readings"]["lane_kind"]["kind"] != "major")):
    r = v["readings"]
    g = lambda k: (r.get(k) or {}).get("value") if (r.get(k) or {}).get("status") == "OK" else None
    dv = r.get("derivatives") or {}
    sym = v["reason"].split(":")[0]
    w(f"| {sym} | {r['lane_kind']['kind']} | {v['label']} | {v['reason'].split(': ', 1)[1]} | {f2((r.get('wake') or {}).get('H'))} | "
      f"{f2(g('continuation'))} | {f2(g('exhaustion'))} | {f2(g('extension'))} | {f2(g('short_term_fade'))} | "
      f"{f2(g('pace_ignition'))} | {f2(g('buy_juice'))} | {f2(g('liquidity_deep_check'))} | "
      f"{(dv.get('1h') or {}).get('state', '—') if dv.get('status') == 'OK' else dv.get('status', '—')} | "
      f"{(dv.get('funding') or {}).get('state', '—') if dv.get('status') == 'OK' else '—'} |")
w("\nTrust is security (GoPlus) + pool authority (approved factory, or verified v4 PoolId without a custom hook) + pool "
  "stability (no > 25% net liquidity pull in 24h on the current pool; a main-pool change in the last 24h is UNTRUSTED only "
  "if the new pool is shallower or unverified, while a move to a deeper verified pool keeps the verdict with a \"Main pool "
  "moved to a deeper pool\" note). Pool size is not a trust criterion. Stablecoins (known list, or a 30-day price within "
  "$0.97–$1.03 with daily volatility ≤ 0.5%) are excluded from the pot.\n")
thin = [v for v in vs if (v["readings"].get("thin_pool") or {}).get("thin")]
w(f"### Thin pools ({len(thin)})\n")
w("Pools under $100k keep their normal verdict and get a warning with the largest buy that keeps estimated price impact "
  "under 2%. The size comes from on-chain quotes of the pool itself (V2 router, QuoterV2, PancakeSwap QuoterV2, V4Quoter) "
  "for a ladder from $5 to $20k, measured against a $1 quote so the pool fee cancels out. It's refreshed every 10 minutes.\n")
if thin:
    w("| Token | Label | Venue | Pool liquidity | Max buy (< 2% impact) | Basis |")
    w("|---|---|---|---|---|---|")
    for v in sorted(thin, key=lambda v: v["readings"]["thin_pool"]["liquidity_usd"] or 0):
        tp = v["readings"]["thin_pool"]
        w(f"| {v['reason'].split(':')[0]} | {v['label']} | {v['readings']['pool']['venue']} | {money(tp['liquidity_usd'])} | "
          f"{money(tp['max_buy_usd_2pct']) if tp.get('max_buy_usd_2pct') is not None else 'UNRESOLVED'} | "
          f"{(tp.get('basis') or '—').split(' (')[0]}{' — ' + tp['note'] if tp.get('note') else ''} |")
# ---------------- actions ----------------
w("\n## Actions (Uniswap Trading API, read-only)\n")
acts = [(v, v.get("action")) for v in vs]
st = Counter((a or {}).get("stance", "null (NO_DATA)") for _, a in acts)
quoted = [(v, a) for v, a in acts if a and a.get("quote") and a.get("route")]
errs = Counter(a["quote_error"].split(":")[0] for _, a in acts if a and a.get("quote_error"))
w("Stances: " + ", ".join(f"**{k}** {n}" for k, n in st.most_common()) + ".")
unres = [v["reason"].split(":")[0] for v, a in acts if a and a.get("quote") and not a.get("route")]
if unres:
    w(f"Max size UNRESOLVED (API price vs our mid differ > 5%): {', '.join(unres)}.")
w(f"Quoted: {len(quoted)}; quote errors: " + (", ".join(f"{k} ({n})" for k, n in errs.most_common()) or "none") + ".")
via = sum(1 for _, a in quoted if a["route"]["uses_main_pool"])
w(f"The API's $1,000 route goes through our main pool for {via} of {len(quoted)} quoted tokens.\n")
thinq = [(v, a) for v, a in quoted if a.get("thin_pool")]
if thinq:
    w("| Token | Label | Max buy (< 2% impact) | $100 cost | API route ($1,000) |")
    w("|---|---|---|---|---|")
    for v, a in sorted(thinq, key=lambda x: x[1]["max_buy_usd_2pct"] or 0):
        w(f"| {v['reason'].split(':')[0]} | {v['label']} | {money(a['max_buy_usd_2pct'])} | "
          f"{a['pre_trade_cost']['usd_100_trade']['total_pct']}% | {a['route']['summary'][:70]} |")
w("\nTradeable labels (HOT, HOT_STRETCHED, COOLING, WAIT) get $100 and $1,000 quotes (ETH in, or USDC when the main "
  "pool is quoted in a stablecoin), the largest buy under 2% impact (vs a $10 reference quote, bisected), the API's "
  "route compared with our main pool, suggested slippage, steps and a pre-trade cost check. COOLED gets "
  "no_new_position, UNTRUSTED dont_buy with the failing check, NO_DATA no action.\n")

# ---------------- unresolved ----------------
w("## Unresolved states\n")
uc = Counter()
for v in vs:
    for k, x in v["readings"].items():
        if isinstance(x, dict) and x.get("status") == "UNRESOLVED":
            uc[(k, (x.get("why") or "")[:70])] += 1
w("| Reading | Why | Tokens |")
w("|---|---|---|")
for (k, why), n in uc.most_common(25):
    w(f"| {k} | {why} | {n} |")
w("\nUNRESOLVED is never treated as positive or trusted. The 2-minute price observations (`price_obs`) started with this "
  "deployment, so Wake and Current Heat need 40 minutes of them before they can resolve. The 120m trade packet is "
  "backfilled 2h from on-chain logs when an epoch opens.\n")

# ---------------- leaderboards ----------------
w("## Leaderboards\n")
for title, key, val in (("Hot now (HOT, ranked by H)", "hot_now", f2), ("Worth buying (HOT/COOLING, no derivatives caution, by Continuation)", "worth_buying", f2)):
    rows = LB.get(key) or []
    w(f"**{title}:** " + (", ".join(f"{e['symbol']} ({val(e['value'])})" for e in rows[:15]) or "empty. Nothing qualifies right now.") + "\n")
by = (LB.get("best_this_year") or {})
w("**Best this year**\n")
w("| # | By 1-year return | 1y | By YTD | YTD |")
w("|---|---|---|---|---|")
a, b = by.get("by_1y") or [], by.get("by_ytd") or []
for i in range(max(len(a), len(b))):
    x = a[i] if i < len(a) else None
    y = b[i] if i < len(b) else None
    w(f"| {i + 1} | {x['symbol'] if x else ''} | {pct(x['value']) if x else ''} | {y['symbol'] if y else ''} | {pct(y['value']) if y else ''} |")

# ---------------- track record ----------------
w("\n## Track record\n")
w(f"`verdict_history` has {one('SELECT count(*) FROM verdict_history')} label changes, each with the price at the call and the full readings. "
  "The scorer fills the price 1h, 6h and 24h later from `price_obs`. Hits: a HOT or HOT_STRETCHED call is a hit if the price "
  "rose, a COOLING or COOLED call is a hit if it fell.\n")
w("| Label | Calls | 1h scored / hit rate | 6h | 24h |")
w("|---|---|---|---|---|")
for k, d in (LB.get("track_record") or {}).items():
    cell = lambda h: f"{d[h]['scored']} / {pct(d[h]['hit_rate']) if d[h]['hit_rate'] is not None else '—'}"
    w(f"| {k} | {d['calls']} | {cell('1h')} | {cell('6h')} | {cell('24h')} |")
w("\nThis is a stub until calls age past 1h, 6h and 24h.\n")

# ---------------- ingestion health ----------------
w("## Ingestion, gaps and errors\n")
w(f"- {one('SELECT count(*) FROM swaps'):,} swaps and {one('SELECT count(*) FROM lp_events'):,} LP events in total. "
  f"{one('SELECT count(*) FROM pool_epochs WHERE end_ts IS NULL')} open epochs, and {one('SELECT count(*) FROM price_obs'):,} price observations.")
w("- Swap source mix (last 2h): " + ", ".join(f"{r[0]} {r[1]:,}" for r in q(
    "SELECT source, count(*) FROM swaps WHERE block_ts > strftime('%s','now')-7200 GROUP BY 1")))
w(f"- Gaps: {one('SELECT count(*) FROM gaps')} recorded, {one('SELECT count(*) FROM gaps WHERE resolved_ts IS NULL')} open.")
for g in q("SELECT * FROM gaps ORDER BY id DESC LIMIT 8"):
    w(f"  - `{g['stream']}` from block {g['from_block']}: {g['reason']} → {g['resolution'] or 'OPEN'}")
w(f"- Errors logged: {one('SELECT count(*) FROM errors')}. Most recent:")
for e in q("SELECT job, source, substr(message,1,150) m, count(*) n, max(ts) last FROM errors GROUP BY 1,2,3 ORDER BY last DESC LIMIT 10"):
    w(f"  - {e['last'][:16]} {e['job']}/{e['source']} ×{e['n']}: {e['m']}")
w("")

w("## Formula interpretation notes\n")
w("The formulas are implemented as written in Petty_Larceny_Formulas.md. Where the source leaves a detail open, this is the choice made:\n")
for s in readings.INTERPRETATIONS:
    w(f"- {s}")
w("- Verdict precedence: UNTRUSTED > NO_DATA (≥ 5 of 9 readings UNRESOLVED) > COOLED > HOT_STRETCHED > COOLING > HOT. "
  "Anything else gets **WAIT**, a label from the shared shape, with the reason stated.")
w("- UNTRUSTED also covers security that isn't PASS (spec: missing security evidence can't become trusted). "
  "Liquidity pulled = net LP burns minus mints in USD over the last 24h, out of current liquidity plus that amount.")
w("- Derivatives: direction uses the 1h comparison for the verdict, with 24h also reported. OI history only exists from our own "
  "5-minute polls (Hyperliquid serves no OI history), so the 24h OI comparison is UNRESOLVED until 24h of polls exist. "
  "Funding z uses Hyperliquid's hourly `fundingHistory` over 7 days and needs at least 5 days of it.\n")
w(open(os.path.join(ROOT, "src", "REPORT_STATIC.md")).read())
open(os.path.join(ROOT, "REPORT.md"), "w").write("\n".join(L) + "\n")
print("wrote REPORT.md")
