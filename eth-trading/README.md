# eth-trading: handoff

Ethereum mainnet signals for HubX. Read-only: no wallets and no transactions. GMGN nominates tokens, the Picker admits them to a pot only after their pools are proven on-chain, and every 2 minutes each pot token gets a verdict in the shared HubX shape.

`REPORT.md` holds the live numbers (pot, Picker counts, verdicts, thin pools, leaderboards, unresolved readings). Regenerate it with `python3 src/report.py`.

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

2. **Pool authority.** Approved quotes are WETH, USDC, USDT and DAI. Uniswap v4 also accepts native ETH, priced as WETH.

   | Venue | How a pool is proven |
   |---|---|
   | Uniswap v2 | factory lookup; the pool's `factory()` and `token0()` are checked |
   | Uniswap v3 (fees 100/500/3000/10000) | same as v2 |
   | PancakeSwap v3 (fees 100/500/2500/10000) | same as v2 |
   | Uniswap v4 (singleton PoolManager `0x000000000004444c5dc75cb358380d2e3de08a90`) | pools come from on-chain `Initialize` events, indexed incrementally into `v4_pools`; the PoolId must equal `keccak256(currency0, currency1, fee, tickSpacing, hooks)`, and the canonical StateView must return live state |

   - **Authoritative pool:** the deepest pool with swaps and a usable price. It is sticky and only switches when another pool is 25% deeper.
   - **v4 reserves:** a singleton has no per-pool balance, so liquidity is the position principal from the pool's full tick map. Tick maps are stored in `v4_tickmaps` and refetched only after a ModifyLiquidity. The map must reproduce the live in-range liquidity exactly, otherwise reserves stay UNRESOLVED.
   - **v4 hooks:** any non-zero hooks address is an unknown custom hook. Hook-free pools win authoritative selection. A hooked pool is used only when the token has no usable hook-free pool; it is tracked, but flagged "custom hook" and UNTRUSTED.

3. **Picker** (original Petty Larceny gates; no volume floor):

   | Lane | Gates |
   |---|---|
   | Normal | authoritative liquidity ≥ $5k, ≥ 100 transactions in 24h, a valid authoritative pool and a usable price |
   | Fresh Pool | pool age > 20 min, ≥ 50 transactions, liquidity ≥ $3k |

   - *Transactions* are 24h Swap events summed across the token's measured approved pools: up to 3 deepest per venue type, PancakeSwap's 12 deepest, and v4's 3 deepest by in-range depth.
   - Missing evidence fails as UNRESOLVED and never passes.
   - GoPlus security (cached 12h) applies to both lanes. FAIL means honeypot, can't sell all, can't buy, tax ≥ 10%, or pausable transfers with a live owner.
   - **When GoPlus omits fields:** GoPlus leaves out `is_honeypot` and the sell tax for most proxy contracts (`is_proxy=1`). The missing fields are then filled from honeypot.is (`/v2/IsHoneypot`, keyless; it simulates a buy and a sell), and the source becomes `goplus:token_security/1+honeypot.is`.
   - **Retries:** a token still unresolved is retried after 50 minutes. A failed or rate-limited call is never cached as checked, and GoPlus 4029 backs off 15, 30 and then 60 s. Batches are 10 tokens per call.

4. **Pot and rotation.**
   - Size: target 150, soft minimum 100 (reported, never padded), hard maximum 200.
   - An entrant must beat the weakest incumbent's score by ×1.25 + 0.25 once the pot is at target, and every token stays at least 2.5h.
   - Removal is immediate for a security failure, an invalid pool, an unusable price or a liquidity collapse.
   - Otherwise a token leaves after 3 runs absent from GMGN, 6h without meaningful swaps, or 2 liquidity failures.
   - Majors (ETH, BTC, gold) are benchmarks outside the count.
   - **Stablecoins and other pegged assets are excluded** (they never trend and waste slots). Freed slots go back to the Picker; the gates are unchanged. A token is excluded when either of these holds:
     - **Known list:** its address is in `STABLES` / `NON_QUOTE_STABLES` or its symbol is in `STABLE_SYMBOLS` (in `src/common.py`). The list covers USDC, USDT, DAI, USDe, sUSDe, frxUSD, sfrxUSD, PYUSD, FDUSD, crvUSD, GHO, USDS, LUSD and RLUSD, plus others found in the pot or in GMGN rankings (names confirmed on-chain): mUSD, FIDD, ZCHF, USDf, bUSD0, USDD, USD1, EURC, EURCV and more.
     - **Behaviour:** over the last 30 days every daily price is within $0.97–$1.03, and the stdev of daily log returns is ≤ 0.5%. Prices come from the Uniswap v3 token entity (v2 for v2-only tokens), and at least 25 daily prices are needed to judge. Each result is cached 7 days in `kv` under `stable_check:<token>`.

     An incumbent stablecoin is removed with reason "stablecoin". The current exclusions are in `kv` under `stables_excluded`.

5. **Tracking (every 2 min).** `eth_getLogs` collects Swap/Mint/Burn for v2, v3 and PancakeSwap pools from free public RPCs, with the Uniswap subgraph as fallback for v2/v3.
   - **v4 logs:** Swap and ModifyLiquidity come from the PoolManager, filtered by topic1 = PoolId. Swap amounts are the swapper's deltas and are negated into pool flow, verified against receipts.
   - **v4 LP amounts:** computed from the liquidity delta and tick range at the pool price at that event (its previous swap, or slot0 at the prior block).
   - **Observations:** a 2-minute on-chain price and reserve observation is taken for every pool. A new epoch backfills 2h of history.
   - **LP repair:** LP events stored without a USD value get one from the nearest price observation or trade within 30 minutes.

6. **Signals.**
   - **Readings** follow `Petty_Larceny_Formulas.md`; interpretation notes are in `REPORT.md`. Hyperliquid derivatives rules apply where a perp exists.
   - **Pools read vs main pool.** The main pool (deepest verified) alone drives liquidity, thin-pool sizing, trust, the action, the 2-minute price observations (Wake / Current Heat) and the Liquidity Deep Check (its own 30-minute flow against its own depth). The trade-based readings (Continuation, Short-Term Fade, Extension, Exhaustion, Pace/Ignition, Buy Juice) read one USD trade stream merged from the main pool plus the token's other active pools (`src/readpools.py`, table `read_pools`).
     - **Which extra pools:** approved v2/v3/PancakeSwap/v4 pools of the token with a swap in the last 24h and at least 5% of the token's 24h volume.
     - **Discovery and RPC cost:** candidates come from `venue_pools`, which the pot run already fills from the factory lookups and the v4 `Initialize` index, so discovery costs no extra RPC calls. Extra pools are tracked for Swap only (no Mint/Burn) and refreshed every cycle from the hourly stats.
     - **Fail closed:** a v4 pool with a custom hook or an unverified PoolId is never read. An extra pool is read only once its 2h backfill has caught up and it has no open gap; until then it shows as "not read yet".
     - **Merge rule:** the stream is the union of each pool's canonical trades (one per transaction per pool), so an arbitrage between two read pools counts as a buy on one and a sell on the other. Netting the whole transaction would delete those trades (DOGE fell from 31 trades to 9).
     - **Output:** `readings.main_pool` (pool, venue, quote, liquidity) and `readings.pools_read` (each pool's role, venue, 24h volume share and read status). `_meta` has `trades_120m` (merged), `trades_120m_main` and `pools_read`.
   - **Trust = security (GoPlus) + pool authority + pool stability.** A verdict is UNTRUSTED for:
     - a security FAIL (pending security does not make a verdict UNTRUSTED);
     - a v4 custom hook;
     - unreadable liquidity;
     - a net liquidity pull of more than 25% in 24h on the current pool, or a removal of unresolved size;
     - a main-pool change within 24h to a **shallower or unverified** pool (an unverified pool is a v4 pool whose PoolId doesn't hash from its key, or one with a hook), or where the new pool's depth was never measured.

     Pool size is not a trust criterion.
   - **Security pending.** If GoPlus and honeypot.is together can't answer the honeypot and sell-tax questions, the token keeps the verdict its readings give. `readings.trust.security` is then `"pending"` and the reason ends with *"; security check pending"*. Today that happens when honeypot.is has no pair (404) or its simulated buy reverts; neither counts as a FAIL.
   - **Old pool depth unknown.** For a move to a verified pool whose depth is known, where the old pool was never measured, the verdict is kept with the note *"pool moved, old depth unknown (…)"*.
   - **Main pool moved to a deeper pool.** A move to a deeper, verified pool (v2/v3/PancakeSwap via an approved factory, or v4 with no hooks) keeps the normal verdict. The reason gets a note, for example *"Main pool moved to a deeper pool (v3 0x4786…4c0f -> v3 0xea4b…2ab6, liquidity $454,787 -> $686,794)"*. Depth is the old epoch's last on-chain liquidity reading against the new epoch's first, and the new pool is followed from then on. Re-entering the pot on the same pool isn't a pool change.
   - **Thin pools (< $100k)** keep their normal verdict plus a warning in `reason` and `readings.thin_pool`, for example *"thin pool: pool is $27.6k; keep buys under ~$250 to stay under 2% impact"*.
     - The size comes from read-only on-chain quotes of the pool itself: UniswapV2Router02 `getAmountsOut`, Uniswap QuoterV2, PancakeSwap QuoterV2, Uniswap V4Quoter.
     - The quotes cover a $5–$20k ladder. Impact is measured against a $1 quote, so the pool fee cancels out, including v4 dynamic fees. The size is interpolated at 2% and re-quoted every 10 minutes.
     - Quotes run the real pool code, so tick crossings and hook logic are included.
   - **NO_DATA** means 5 or more of the 9 readings are UNRESOLVED. Reading all active pools resolved 17 tokens at the same instant (98 → 81 NO_DATA with main-pool-only vs merged readings), including RLB, RAIL, LIT, INJ and WLD. Before the merge, on 2026-12-05, NO_DATA had three causes, none a bug:
     - the main pool has fewer than 12 of 40 three-minute bins with trades in 120m;
     - most trading happens on a shallower approved pool (the authoritative pool is the deepest, by design);
     - the epoch is under 40 minutes old and resolves on its own.

     Ingestion matched on-chain Swap logs for 124 of 125 swaps on the quiet pools; the one missing swap was within the cursor's lag.
   - **Actions** (`src/actions.py`, `src/uniswap_api.py`; read-only, HubX never executes):

     | Label | Action |
     |---|---|
     | HOT | `entry_candidate` |
     | WAIT | `watch`, plus a `trigger` that restates the HOT rule with the current readings |
     | HOT_STRETCHED | `dont_chase`, plus `pullback_level_usd`: the price at which Extension stops reading positive at the current rise time and flow |
     | COOLING | `no_adds` |
     | COOLED | `no_new_position`, with `if_holding` "take profit / tighten the stop" (no quote) |
     | UNTRUSTED | `dont_buy`, plus the exact `failing_check` (no quote) |
     | NO_DATA | `action: null`, with the reason in `readings.action_status` |

     - **Quotes for tradeable labels:** HOT, HOT_STRETCHED, COOLING and WAIT get live Uniswap Trading API quotes (`/v1/quote`, `CLASSIC`, V2/V3/V4). The input is native ETH, or USDC when the main pool is quoted in a stablecoin. The key is `UNISWAP_API_KEY` in `~/hubx/.env`.
     - **Fields:** $100 and $1,000 quotes (tokens out, price impact, cost against mid, gas in USD); the API's route compared with our main pool (`uses_main_pool`, `share_through_main_pool`, and any hooked v4 pools as `route_warning`); `max_buy_usd_2pct`; `suggested_slippage_pct` (the API's auto slippage); `steps` (approval, the Uniswap app link, the Universal Router from the quote).
     - **Flags:** `thin_pool` is true when the max buy is under $500; the verdict reason then says "thin pool: keep buys under ~$X; larger buys move the price" (words and the size only, no gates). `cost_warning` fires when gas plus fees and impact exceed 3% of a $100 trade.
     - **Price impact definition:** the quote's cost against our main pool's on-chain mid price, minus the route's pool fee tiers, the GoPlus buy tax, and a fixed offset. The fixed offset is a cost that a $5 quote on the same pools already shows, such as an undisclosed tax or our mid lagging; above 1% it's flagged as `cost_offset_warning`.
     - **Not used:** the API's own `priceImpact` (not monotonic in size), and a tiny reference quote (it takes different, gas-aware routes). See `FEEDBACK.md`.
     - **Max buy search:** bracket with the $100 and $1,000 quotes (probe $5k and $20k above), then 3 geometric bisection steps.
     - **Schedule:** HOT, HOT_STRETCHED and COOLING are re-quoted every cycle; WAIT every 30 minutes; any token at once when its label differs from the label it was last quoted under (`label_at_quote` in `kv` `uq:<token>`). Label changes go first in the cycle, then the HOT group, then WAIT.
     - **Refresh vs full sizing:** a refresh is 2 calls ($100, $1,000) and keeps the last max-buy size. The full size search (4–8 calls) reruns when it's older than 1 h (HOT group) or 8 h (WAIT), or when the fresh quotes put the 2% size in a different bracket.
     - **Budget:** paced at 4/s (the key's measured limit is 6/s, see `FEEDBACK.md`), at most 150 per cycle, hard stop at 14,500 per UTC day (counted from `kv` `budget_day:<date>`); a stale quote is shown with its `quoted_at` once the budget is used. A failed quote (e.g. no route) is cached on the same schedule, so it isn't retried every cycle.
     - **Failures:** if a quote fails, the action keeps its stance with `quote: null` and `quote_error`. If the API's price and our mid differ by more than 5%, the max size is UNRESOLVED.
     - **PancakeSwap v3 main pools:** venue "PancakeSwap v3" with a pancakeswap.finance link; the quote covers Uniswap pools only.
   - **Label precedence:** UNTRUSTED > NO_DATA > COOLED > HOT_STRETCHED > COOLING > HOT > WAIT.
   - Label changes go to `verdict_history` and are scored at 1h, 6h and 24h.

## Verification

| What | Result |
|---|---|
| Uniswap v2/v3 decoder (step 1) | 288 swaps and 6 LP events identical to the subgraph |
| PancakeSwap v3 Swap decoder | 38/38 transactions match receipt ERC-20 transfers (Uniswap v3 control 40/40) |
| Uniswap v4 Swap decoder | 153 transactions, 0 mismatches against receipt transfers into and out of the PoolManager: 43 hook-free and 24 hooked on both legs; 59 hook-free and 27 hooked native-ETH pools on the ERC-20 leg |
| v4 PoolId from key | 300/300 |
| v4 tick-map reserves | the walked in-range liquidity equals `getLiquidity()` for 299/300 pools; the other one is UNRESOLVED |

## Track record (`src/trackrecord.py`, `out/track_record.json`)

- **Episode:** every published verdict change in `verdict_history` (a token's first verdict included) gets a row in `track_record` with the same id.
- **Reference price:** the main pool's on-chain mid at the call.
- **Scoring:** 1h, 6h and 24h windows from the stored swaps on that main pool. Trades under $10 are ignored as dust, and trade prices are fee-adjusted towards the mid.
  - Return = last trade in the window (the pool's mid at the window end if there was no trade).
  - Max gain / max drawdown = best / worst trade in the window, each against the reference.
- **Stances follow the action:** HOT is "buy" (a hit if the price rose). HOT_STRETCHED ("don't chase"), COOLED and UNTRUSTED are "don't buy" (a hit if it fell). Other labels get return stats only.
- **Signal-exit trades (the primary score):** each HOT call is a trade.
  - Entry: the main pool's mid at the call.
  - Exit: the mid at the first of: the label turns COOLING, COOLED, UNTRUSTED or NO_DATA (WAIT, HOT_STRETCHED and repeat HOT calls keep the trade); Exhaustion or Short-Term Fade turns positive; Buy Juice dries up (no recent trading after having been measurable during the hold); liquidity pulled, or the pool turns thin; or the token leaves the pot.
  - Per trade: return, hold time, max gain and max drawdown while held, and the exit reason (table `signal_trades`, rebuilt every run).
  - HOT_STRETCHED is tracked the same way as "don't buy", from its call until its label changes or a reading exit fires.
  - `out/track_record.json` has `signal_exits` (trades, win rate, mean/median return, median hold, edge vs the pot average over the same holds, breakdown by exit reason) and `fixed_windows` (the 1h/6h/24h table) as the secondary view.
- **In the HOT action:** the note is set from the signal-exit result ("exit when HubX flags cooling …; typical hold ~X"). `action.track_record` carries the signal-exit figures plus the 1h/6h fixed windows.
- **Baselines:** the same-window average of all other pot tokens, and doing nothing. Edges are stance-signed.
- **Unscored windows** are kept with a reason and never guessed: still open, main pool changed, open swap gap, or nothing to end the window on.
- **Schedule:** runs every 10 min from signals and rescores only unfinished episodes. `python3 src/trackrecord.py` forces a run (about 10 s on a full day).
- **Output:** `out/track_record.json` has counts, hit rates and mean/median returns per label and horizon. It contains no thresholds.

### Rotation test (one-off backtest)
`src/rotation.py` tests quick rotations on every HOT call: exit at the first of take-profit +3/+5/+8%, stop -3/-5% or
max hold 10/20/30 min (18 combos), at $100 and $500, net of real costs at the time (pool fee incl. v4 live lpFee, price
impact from archive pool state, GoPlus tax, gas from block fees x median gasUsed of real router swaps). Unscored trades
keep their reason. Output: `out/rotation_test.json`, `out/ROTATION_TEST.md`. Only if a combo is clearly positive at both
sizes (rule fixed in advance, see the file) does the HOT action note get "suggested rotation: take +X%, stop -Y%, out
within Z min". One day of data in a falling market; choosing the best combo is fitting.

## Budgets (measured 2026-12-05, pot of 144 plus 4 majors)

| Source | Limit we pace to | Measured use | Daily projection |
|---|---|---|---|
| Graph | 1 req/s; 3,300/day budget | 31 per pot run, plus about 30 per 6-hourly yearperf run | about 870/day (26%) |
| Public RPC (publicnode/Tenderly/BlockPI/drpc) | 2 / 2 / 1 / 1 req/s; multicall batches alternate publicnode and Tenderly | 35–50 per 2-minute cycle (23–25 s), with 151 main and 76 extra read pools (39 on average before the extra pools); about 230–280 per pot run | about 25–30k/day, about 0.35 req/s average |
| GMGN | 1.2 s pacing, honours rate-limit reset | 12 per run | 288/day |
| GoPlus | 1 batch of 10 per 25 s | 11 batches when about 60 tokens enter at once; otherwise 1–3 (12h cache) | about 30–60/day |
| Uniswap Trading API | 4 req/s (key limit measured at 6/s), at most 150 per cycle, hard stop 14,500 per UTC day | measured 16:00–16:30 UTC with about 78 WAIT and 2–3 HOT-group tokens: 267 calls in 12 cycles (6–71 per cycle, peaks when a batch of WAIT tokens comes due), about 22 per cycle | about 13k/day at that mix (584 cycles/day); about 14k/day with the day's average HOT-group size (3.4); a busy day stops at 14,500 and shows cached quotes with `quoted_at` |
| Hyperliquid | 0.5 req/s | 1 per 5 minutes, plus an hourly funding and candle backfill for each perp-listed token | about 2k/day |

Each job logs its requests by source to `logs/collector.log`, and daily totals accumulate in `kv` under `budget_day:<UTC date>`.

**One-off costs:**
- The first v4 index is 22–30 calls over about 4 minutes.
- The first tick-map fetch takes about 6 minutes for about 600 pools.
- A batch of new epochs makes the next tracking cycle about 250 s and about 500 RPC calls.
- Turning on the extra read pools (76 pools, each with a 2h backfill) took one 313 s cycle and 627 calls.

**RPC cooldown:** an endpoint still returning HTTP 429 after its retries is skipped for 5 minutes. On 2026-12-05 Tenderly stayed rate-limited and stretched one pot run to 892 s; the cooldown sends those calls to the next endpoint straight away.

**Steady state:** the pot run takes 3–6 minutes per hour (most of it GoPlus pacing when many tokens enter) and blocks the 2-minute cycle while it runs. The cursors catch up without gaps.

## Open items

- **Uniswap Trading API notes** for the prize write-up are in `FEEDBACK.md`.
- **OI direction over 24h** needs 24h of our own 5-minute polls before it resolves.
