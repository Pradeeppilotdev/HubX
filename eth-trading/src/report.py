"""Generate REPORT.md from the live database: python3 src/report.py"""
import os, time
from datetime import datetime, timezone
from common import DB_PATH, ROOT, db

conn = db()
q = lambda s, *a: conn.execute(s, a).fetchall()
one = lambda s, *a: conn.execute(s, a).fetchone()[0]
pct = lambda v: "—" if v is None else f"{v * 100:+.1f}%"
money = lambda v: "—" if v is None else (f"${v / 1e6:,.1f}M" if v >= 1e6 else f"${v:,.0f}")
short = lambda a: f"`{a[:6]}…{a[-4:]}`" if a else "—"
utc = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M:%S") if t else "—"


def num(v):
    if v is None:
        return "—"
    a = abs(v)
    return f"{v:,.2f}" if a >= 1 else f"{v:.6g}"


L = []
w = L.append
run = q("SELECT * FROM discovery_runs WHERE status='ok' ORDER BY id DESC LIMIT 1")[0]
w("# eth-trading — Step 1 data layer report\n")
w(f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC from `data/eth.db` "
  f"({os.path.getsize(DB_PATH) / 1e6:.1f} MB). Ethereum mainnet only. The layer is read-only, with no wallets and no signals.\n")

w("## Contents at a glance\n")
first = one("SELECT min(ts) FROM discovery_runs")
w(f"- Collecting since {first[:16].replace('T', ' ')} UTC. Discovery has run {one('SELECT count(*) FROM discovery_runs')} times.")
w(f"- {one('SELECT count(*) FROM swaps'):,} swaps and {one('SELECT count(*) FROM lp_events'):,} LP events "
  f"(mints and burns) across {one('SELECT count(*) FROM pool_epochs')} pool epochs, {one('SELECT count(*) FROM pool_epochs WHERE end_ts IS NULL')} of them open.")
w(f"- Source mix for swaps: " + ", ".join(f"{r[0]} {r[1]:,}" for r in q("SELECT source, count(*) FROM swaps GROUP BY 1")))
w(f"- Daily price rows: {one('SELECT count(*) FROM token_day'):,}. Perp snapshots: {one('SELECT count(*) FROM perp_ctx'):,}.\n")

w(f"## Current top 20 (discovery run {run['id']}, {run['ts'][:16].replace('T', ' ')} UTC)\n")
w(f"The run scanned {run['hour_rows']:,} pool-hours across Uniswap v2 and v3. {run['candidates']} pools had at least 100 transactions, "
  f"and {run['eligible']} of those passed every filter: at least 100 swaps in 24 hours (checked exactly), at least $100k TVL, "
  "not stable/stable, and quoted in WETH, WBTC or a USD stablecoin.\n")
w("| # | Token | 24h vol (all eligible pools) | Pools | Authoritative pool | Proto | Pair | Pool TVL | Epoch |")
w("|---|---|---|---|---|---|---|---|---|")
for r in q("SELECT * FROM top_tokens WHERE run_id=? ORDER BY rank", run["id"]):
    w(f"| {r['rank']} | {r['symbol']} | {money(r['vol24_usd'])} | {r['pool_count']} | `{r['pool']}` | {r['protocol']} | "
      f"{r['symbol']}/{r['quote_symbol']} | {money(r['pool_tvl_usd'])} | `…:{r['epoch_id'].split(':')[-1]}` |")
w("\nEpoch IDs have the form `eth:<token address>:<n>`. When a token's authoritative pool changes, or the token drops out of the "
  "top 20, its epoch closes and a new one starts. Every swap and LP row carries its epoch ID.\n")
rej = q("SELECT reject_reason, count(*) n FROM pool_candidates WHERE run_id=? AND eligible=0 GROUP BY 1 ORDER BY n DESC", run["id"])
if rej:
    w("Pools rejected in this run: " + ", ".join(f"{r[0]} ({r[1]})" for r in rej) + ".\n")

w("## 10 sample decoded swaps\n")
w("These are the latest swaps, one per pool where possible. Side is from the trader's view of the tracked token. "
  "Sender, recipient and origin are stored as separate fields.\n")
w("| Block | Time (UTC) | Tx | Log | Token | Side | Token amt | Quote amt | Exec price | USD | Sender | Recipient | Origin | Source |")
w("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
rows = q("""SELECT s.*, e.symbol, e.quote_symbol FROM swaps s JOIN pool_epochs e USING(epoch_id)
            WHERE e.end_ts IS NULL AND s.rowid IN (SELECT max(rowid) FROM swaps GROUP BY pool) ORDER BY s.usd_value DESC LIMIT 10""")
for r in rows:
    w(f"| {r['block']} | {utc(r['block_ts'])[11:]} | {short(r['tx_hash'])} | {r['log_index']} | {r['symbol']} | {r['side']} | "
      f"{num(r['token_amount'])} | {num(r['quote_amount'])} {r['quote_symbol']} | {num(r['exec_price'])} | {money(r['usd_value'])} | "
      f"{short(r['sender'])} | {short(r['recipient'])} | {short(r['origin'])} | {r['source']} |")

w("\n## Year performance (Uniswap tokenDayData, last 365 days)\n")
w("Returns use the subgraph's daily USD price. The 1y and YTD columns are blank when the token's history doesn't reach back far enough.\n")
w("| Token | Price | 7d | 30d | 90d | 1y | YTD | Days | Src |")
w("|---|---|---|---|---|---|---|---|---|")
asof = one("SELECT max(asof_date) FROM token_perf")
for r in q("""SELECT p.* FROM token_perf p JOIN top_tokens t ON t.token=p.token AND t.run_id=?
              WHERE p.asof_date=? ORDER BY t.rank""", run["id"], asof):
    w(f"| {r['symbol']} | ${num(r['price_usd'])} | {pct(r['r7d'])} | {pct(r['r30d'])} | {pct(r['r90d'])} | {pct(r['r1y'])} | "
      f"{pct(r['ytd'])} | {r['days_available']} | {r['source']} |")

w("\n## Derivatives sample (Hyperliquid, latest poll)\n")
pt = one("SELECT max(poll_ts) FROM perp_ctx")
w(f"Poll at {utc(pt)} UTC. Funding is the hourly rate. OI is in coin units, so k-coins count 1000 tokens per unit.\n")
w("| Coin | Token | Funding (1h) | ≈ APR | Open interest | OI (USD) | Mark | Oracle | Premium | 24h ntl vol |")
w("|---|---|---|---|---|---|---|---|---|---|")
for r in q("SELECT * FROM perp_ctx WHERE poll_ts=? ORDER BY open_interest*mark_px DESC", pt):
    w(f"| {r['coin']} | {r['symbol']} | {r['funding'] * 100:.4f}% | {r['funding'] * 24 * 365 * 100:+.1f}% | {num(r['open_interest'])} | "
      f"{money(r['open_interest'] * r['mark_px'])} | {num(r['mark_px'])} | {num(r['oracle_px'])} | {r['premium'] * 100:+.3f}% | "
      f"{money(r['day_ntl_vlm'])} |")
nomap = [r[0] for r in q("""SELECT symbol FROM pool_epochs WHERE end_ts IS NULL AND token NOT IN
                            (SELECT token FROM perp_ctx WHERE poll_ts=?)""", pt)]
w(f"\nTop-20 tokens with no Hyperliquid perp: {', '.join(nomap) or 'none'}. LSTs and wrapped BTC (wstETH, weETH, cbBTC and similar) "
  "are deliberately not mapped to ETH or BTC perps.\n")

w("## Gaps and errors\n")
gaps = q("SELECT * FROM gaps ORDER BY id DESC LIMIT 20")
og = one("SELECT count(*) FROM gaps WHERE resolved_ts IS NULL")
w(f"- Gaps recorded: {one('SELECT count(*) FROM gaps')}. Open: {og}.")
for g in gaps:
    w(f"  - `{g['stream']}` from block {g['from_block']}: {g['reason']} → {g['resolution'] or 'OPEN'}")
errs = q("SELECT job, source, substr(message,1,160) m, count(*) n, max(ts) last FROM errors GROUP BY 1,2,3 ORDER BY last DESC LIMIT 15")
w(f"- Logged errors: {one('SELECT count(*) FROM errors')}.")
for e in errs:
    w(f"  - {e['last'][:16]} {e['job']}/{e['source']} ×{e['n']}: {e['m']}")
lag = {k: conn.execute("SELECT v FROM kv WHERE k=?", (f"lag:{k}",)).fetchone() for k in ("v3", "v2")}
w(f"- Latest subgraph lag behind chain head, in blocks: v3 {lag['v3'][0] if lag['v3'] else '?'}, v2 {lag['v2'][0] if lag['v2'] else '?'}.\n")

w(open(os.path.join(ROOT, "src", "REPORT_STATIC.md")).read())
open(os.path.join(ROOT, "REPORT.md"), "w").write("\n".join(L) + "\n")
print("wrote REPORT.md")
