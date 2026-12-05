# eth-trading: handoff

Ethereum mainnet signals for HubX. Read-only: no wallets and no transactions. GMGN nominates tokens, the Picker admits them to a pot only after their pools are proven on-chain, and every 2 minutes each pot token gets a verdict in the shared HubX shape.

`REPORT.md` holds the live numbers (pot, Picker counts, verdicts, leaderboards, unresolved readings). Regenerate it with `python3 src/report.py`.

## Where it runs

| What | Where |
|---|---|
| Live collector | VPS `~/hubx/eth-trading`, tmux session `eth-trading` (`./start.sh`, `./stop.sh`) |
| State | `data/eth.db` (SQLite; the only state, and cursors resume from it) |
| Outputs | `out/verdicts.json`, `out/leaderboards.json` (rewritten atomically every 2 minutes) |
| Logs | `logs/collector.log` (each job logs its duration and requests per source), `logs/restarts.log` |
| Keys | `.env` only, never committed: `GRAPH_API_KEY`, `GMGN_API_KEY`, `GOPLUS_APP_KEY`, `GOPLUS_APP_SECRET` |

The VPS folder isn't a git clone. To commit, copy it into a clone without `.env`, `data/`, `logs/` and `out/`, then commit only `eth-trading/` on branch `claude-eth-trading`.

## Pipeline

1. **Discovery (hourly).** 12 GMGN `/v1/market/rank` calls (5m/1h/6h/24h × volume/swaps/price change), each requesting 100 rows with filter `not_honeypot`. GMGN only nominates tokens. 6h and 24h price change are ordered by `change1h`, because GMGN offers no longer price-change ordering; this is recorded in provenance.
2. **Pool authority.** Pools are resolved only through the approved factories: Uniswap v2, Uniswap v3 (fees 100/500/3000/10000) and PancakeSwap v3 (fees 100/500/2500/10000), against WETH, USDC, USDT and DAI. Each pool's `factory()` and `token0()` are checked. The authoritative pool is the deepest one with swaps and a usable price. It is sticky and only switches when another pool is 25% deeper.
3. **Picker** (original Petty Larceny gates; no volume floor):

   | Lane | Gates |
   |---|---|
   | Normal | authoritative liquidity ≥ $5k, ≥ 100 transactions in 24h, a valid authoritative pool and a usable price |
   | Fresh Pool | pool age > 20 min, ≥ 50 transactions, liquidity ≥ $3k |

   - *Transactions* are 24h Swap events summed across the token's measured approved pools: up to 3 deepest per token, with PancakeSwap measured for the 12 deepest pools.
   - Missing evidence fails as UNRESOLVED and never passes.
   - GoPlus security applies to both lanes, cached for 12h. FAIL means honeypot, can't sell all, can't buy, tax ≥ 10%, or pausable transfers with a live owner; any of these blocks entry.
4. **Pot and rotation.**
   - Size: target 150, soft minimum 100 (reported, never padded), hard maximum 200.
   - An entrant must beat the weakest incumbent's score by ×1.25 + 0.25 once the pot is at target, and every token stays at least 2.5h.
   - Removal is immediate for a security failure, an invalid pool, an unusable price or a liquidity collapse.
   - Otherwise a token leaves after 3 runs absent from GMGN, 6h without meaningful swaps, or 2 liquidity failures.
   - Majors (ETH, BTC, gold) are benchmarks outside the count. Pegged and wrapped copies are grouped under their underlying.
5. **Tracking (every 2 min).** `eth_getLogs` collects Swap/Mint/Burn for every open pool epoch from free public RPCs, with the Uniswap subgraph as fallback. A 2-minute on-chain price and reserve observation is taken by multicall. A new epoch backfills 2h of history.
6. **Signals.**
   - Readings follow `Petty_Larceny_Formulas.md` exactly; interpretation notes are in `REPORT.md`.
   - Hyperliquid derivatives rules apply where a perp exists.
   - Trust check: a verdict is UNTRUSTED if liquidity is under $100k, more than 25% of liquidity was pulled in 24h, the pool changed within 24h, or security isn't PASS.
   - Label precedence: UNTRUSTED > NO_DATA > COOLED > HOT_STRETCHED > COOLING > HOT > WAIT.
   - Label changes go to `verdict_history` and are scored at 1h, 6h and 24h.

## Budgets (measured 2026-12-04, pot of 86 plus 4 majors)

| Source | Limit we pace to | Measured use | Daily projection |
|---|---|---|---|
| Graph | 1 req/s; 3,300/day budget | 33 per pot run, plus about 18 per yearperf run | about 870/day (26% of budget) |
| Public RPC (publicnode/Tenderly/BlockPI/drpc) | 2 / 2 / 1 / 1 req/s | about 25 per 2-minute cycle, about 10 s per cycle; about 46 per pot run | about 19k/day, about 0.2 req/s |
| GMGN | 1.2 s pacing, honours rate-limit reset | 12 per run | 288/day |
| GoPlus | 1 batch of 10 per 25 s | 6 batches this run (12h cache) | about 20–40/day |
| Hyperliquid | 0.5 req/s | 1 per 5 minutes, plus an hourly backfill | about 300/day |

Each job logs its requests by source to `logs/collector.log`, and daily totals accumulate in `kv` under `budget_day:<UTC date>`.

- **New epochs backfill once.** Admitting many tokens at once makes the next tracking cycle long: 37 new epochs took 152 s and about 310 RPC calls. That happens once per batch of entrants.
- **The pot run takes about 3 minutes** and blocks the 2-minute cycle while it runs. The cursors catch up without gaps.

## Open items

- **Pot is 86, below the soft minimum of 100.** Among 191 candidates the binding gate is < 100 transactions (68 fail it). Another 32 have no approved pool (mostly Uniswap v4 liquidity) and 12 have liquidity under $5k. GMGN's 5m rankings return only about 43 rows even when asked for 100.
- **Low-liquidity pot tokens show as UNTRUSTED.** The Picker admits tokens down to $5k liquidity, but the verdict trust check requires $100k, so 17 pot tokens are currently UNTRUSTED for liquidity. A further 12 are UNTRUSTED because GoPlus hasn't answered yet. Those are retried each run.
- **No `UNISWAP_API_KEY` exists**, so every `action` is `null` with "quote unavailable: no API key".
- **OI direction over 24h** needs 24h of our own 5-minute polls before it resolves.
