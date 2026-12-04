# eth-trading — Step 2: pot discovery + signals

Generated 2026-12-04 20:27 UTC from `data/eth.db` (7.0 MB) and `out/`. Ethereum mainnet, read-only, no wallets. Verdicts refresh every 2 minutes in `out/verdicts.json`.

## Pot

- **Size: 49 active** (+0 held as untrusted for diagnosis). The target is 150, the soft minimum 100 and the hard maximum 200.
- **Sources.** GMGN `/v1/market/rank` run 1 at 2026-12-04 20:16 UTC made 12/12 ranking calls (5m/1h/6h/24h × volume/swaps/price change, top 100 each, filter `not_honeypot`), giving **268 unique tokens** with full provenance in `gmgn_obs`. GMGN only nominates tokens. Each pool is proven on-chain through the approved factories (Uniswap v2, Uniswap v3 at 100/500/3000/10000, PancakeSwap v3 at 100/500/2500/10000) against WETH, USDC, USDT and DAI, with `factory()` and `token0()` checked on the pool itself.
- **Authoritative pools by venue:** v2 13, v3 36.
- **Lanes:** normal 49. Fresh-pool factory events seen: 5 (scanned from PairCreated/PoolCreated). Only pools whose token is also in the current GMGN set, and that are its first credible liquid WETH/stable market, can enter the Fresh lane.
- **GoPlus security** (12h cache): PASS 39, FAIL 2, UNRESOLVED 8. An UNRESOLVED token can sit in the pot, but its verdict is UNTRUSTED until GoPlus answers.
- **Majors (benchmarks, outside the count):** ETH=WETH (v3 vs USDC), BTC=WBTC (v3 vs WETH), GOLD=PAXG (v2 vs WETH), GOLD=XAUt (v3 vs USDT). Pegged/wrapped copies grouped under their underlying this run: weETH→ETH, tBTC→BTC, cbBTC→BTC, cirBTC→BTC, rETH→ETH.

### Picker (run 1)

49 of 249 candidates pass and 200 fail. normal fail 200, normal pass 47, normal(relaxed) pass 2.

| Fail reason | Tokens |
|---|---|
| vol24<50k | 158 |
| swaps24<40 | 81 |
| liq<50k | 64 |
| no approved authoritative pool | 39 |
| security FAIL | 2 |

Gates: Normal requires authoritative liquidity ≥ $50k, 24h swaps ≥ 40, 24h volume ≥ $50k, a usable price and an approved pool. Fresh requires age ≥ 45m, liquidity ≥ $25k, ≥ 20 swaps, volume ≥ $15k and no hard security failure. Liquidity is the authoritative pool's on-chain reserves. Swaps and volume are summed over the token's measured approved pools.

> **The pot is below the soft minimum (49 < 100).** The binding gate is 24h volume, not liquidity. The spec allows relaxing only liquidity (toward $30k/$15k), and that has been applied, so the pot is reported at its true size rather than padded. To grow it, lower the $50k volume floor or widen GMGN beyond 12×100. That's a decision for you.

Rotation events so far: entered 49. Rules: entrants must beat the weakest removable incumbent by ×1.25 + 0.25 in GMGN score, minimum residence is 2.5h, and removal is immediate for honeypot/sell failure, an invalid pool, an unusable price or a liquidity collapse (< 25% of entry). Normal removal happens after 3 runs absent from GMGN, 6h without meaningful swaps or 2 liquidity failures.

## Current verdicts (2026-12-04T20:27:22Z)

Labels: **NO_DATA** 25, **UNTRUSTED** 13, **WAIT** 13, **HOT** 2.

| Token | Kind | Label | Reason | H (wake) | Cont. | Exh. | Ext. | Fade | Pace | BJ | LD | Perp 1h | Funding |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| PAXG | major | HOT | Continuation positive (0.46), no Exhaustion | — | 0.46 | 0.00 | 0.00 | — | 0.04 | — | 0.20 | FLAT | NEUTRAL |
| BEAM | pot | HOT | Continuation positive (0.33), no Exhaustion | — | 0.33 | 0.00 | 0.00 | — | 0.00 | — | 0.25 | NO_PERP | — |
| WETH | major | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.34 | — | — | FLAT | NEUTRAL |
| WBTC | major | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.07 | — | — | FLAT | NEUTRAL |
| XAUt | major | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.01 | — | 0.07 | NO_PERP | — |
| QNT | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.04 | NO_PERP | — |
| SKY | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.06 | UNRESOLVED | NEUTRAL |
| ENA | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.01 | — | 0.10 | FLAT | CROWDED_SHORT |
| ONDO | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.09 | UNRESOLVED | NEUTRAL |
| SPX | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.02 | — | 0.41 | UNRESOLVED | NEUTRAL |
| NPC | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.64 | 0.00 | 0.33 | NO_PERP | — |
| SNOWMOON | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.44 | NO_PERP | — |
| HYPER | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.02 | — | 0.26 | UNRESOLVED | CROWDED_SHORT |
| ZAMA | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.09 | NO_PERP | — |
| PENDLE | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.01 | — | 0.11 | UNRESOLVED | NEUTRAL |
| UNI | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.02 | — | 0.15 | FLAT | NEUTRAL |
| AAVE | pot | NO_DATA | 5 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.15 | FLAT | NEUTRAL |
| LINK | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.12 | FLAT | CROWDED_SHORT |
| QANX | pot | NO_DATA | 5 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.30 | NO_PERP | — |
| RAIL | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.55 | NO_PERP | — |
| ETHFI | pot | NO_DATA | 5 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.10 | UNRESOLVED | NEUTRAL |
| wTAO | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.35 | NO_PERP | — |
| LIT | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.06 | UNRESOLVED | CROWDED_SHORT |
| TRAC | pot | NO_DATA | 5 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.11 | NO_PERP | — |
| MEME | pot | NO_DATA | 5 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | 0.01 | 0.00 | — | 0.00 | — | 0.15 | UNRESOLVED | NEUTRAL |
| SHFL | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.46 | NO_PERP | — |
| ICP | pot | NO_DATA | 5 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.37 | UNRESOLVED | NEUTRAL |
| COMP | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.05 | — | 0.21 | UNRESOLVED | NEUTRAL |
| ZCHF | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.01 | — | 0.69 | NO_PERP | — |
| puppies | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.54 | NO_PERP | — |
| DOGE | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.04 | — | 0.73 | UNRESOLVED | NEUTRAL |
| REKT | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.44 | NO_PERP | — |
| OHM | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.32 | NO_PERP | — |
| Mog | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.70 | NO_PERP | — |
| FLOKI | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.42 | UNRESOLVED | NEUTRAL |
| AEVO | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.45 | NO_PERP | — |
| SSV | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.28 | NO_PERP | — |
| SUPER | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.43 | UNRESOLVED | NEUTRAL |
| Neiro | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.57 | UNRESOLVED | NEUTRAL |
| HEZ | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.62 | NO_PERP | — |
| PEPE | pot | UNTRUSTED | pool epoch changed 0.2h ago | — | 0.00 | 0.00 | 0.00 | — | 0.07 | 0.00 | 0.22 | FLAT | NEUTRAL |
| NEAR | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | 0.00 | 0.00 | 0.00 | — | 0.01 | 0.00 | 0.27 | FLAT | NEUTRAL |
| WPEARL | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | 0.00 | 0.00 | 0.00 | — | 0.01 | 0.00 | 0.34 | NO_PERP | — |
| STRK | pot | UNTRUSTED | liquidity $49,300 < $100k | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.06 | UNRESOLVED | CROWDED_SHORT |
| RLB | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | — | — | — | 0.23 | — | 0.20 | NO_PERP | — |
| APE | pot | UNTRUSTED | liquidity $44,407 < $100k | — | — | — | — | — | 0.00 | — | 0.18 | UNRESOLVED | NEUTRAL |
| ADI | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | — | — | — | 0.00 | — | 0.13 | NO_PERP | — |
| SPCXon | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | — | — | — | 0.00 | — | 0.51 | NO_PERP | — |
| RNDR | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | — | — | — | 0.00 | — | 0.08 | NO_PERP | — |
| FIDD | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | — | — | — | 0.00 | — | 0.62 | NO_PERP | — |
| FET | pot | UNTRUSTED | liquidity $72,473 < $100k | — | — | — | — | — | 0.00 | — | 0.05 | UNRESOLVED | NEUTRAL |
| NAORIS | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | — | — | — | 0.00 | — | 0.12 | NO_PERP | — |
| TEL | pot | UNTRUSTED | liquidity $77,903 < $100k | — | — | — | — | — | 0.00 | — | 0.06 | NO_PERP | — |

Action: HOT and COOLING tokens would carry a read-only Uniswap API quote ($1,000 USDC → token). **There's no `UNISWAP_API_KEY` in the Keychain or in the HQ env files**, so every action is `null` with `action_status: "quote unavailable: no API key"`.

## Unresolved states

| Reading | Why | Tokens |
|---|---|---|
| wake | 3 observations in 40m (need >= 5) | 53 |
| current_heat | 3 observations in 40m (need >= 5) | 53 |
| continuation | only 9/40 bins have trades (price) | 8 |
| short_term_fade | only 9/40 bins have trades (price) | 8 |
| extension | only 9/40 bins have trades (price) | 8 |
| exhaustion | only 9/40 bins have trades (price) | 8 |
| continuation | only 6/40 bins have trades (price) | 5 |
| short_term_fade | only 6/40 bins have trades (price) | 5 |
| extension | only 6/40 bins have trades (price) | 5 |
| exhaustion | only 6/40 bins have trades (price) | 5 |
| continuation | only 8/40 bins have trades (price) | 5 |
| short_term_fade | only 8/40 bins have trades (price) | 5 |
| extension | only 8/40 bins have trades (price) | 5 |
| exhaustion | only 8/40 bins have trades (price) | 5 |
| continuation | 3 priced bins in last 24m (need >= 4) | 4 |
| continuation | only 10/40 bins have trades (price) | 3 |
| short_term_fade | only 10/40 bins have trades (price) | 3 |
| extension | only 10/40 bins have trades (price) | 3 |
| exhaustion | only 10/40 bins have trades (price) | 3 |
| buy_juice | 27 canonical trades (need > 60 for two blocks) | 3 |
| buy_juice | 55 canonical trades (need > 60 for two blocks) | 3 |
| buy_juice | 13 canonical trades (need > 60 for two blocks) | 3 |
| buy_juice | 10 canonical trades (need > 60 for two blocks) | 3 |
| buy_juice | 44 canonical trades (need > 60 for two blocks) | 2 |
| short_term_fade | priced bins prior=1/8 current=3/4 | 2 |

UNRESOLVED is never treated as positive or trusted. The 2-minute price observations (`price_obs`) started with this deployment, so Wake and Current Heat need 40 minutes of them before they can resolve. The 120m trade packet is backfilled 2h from on-chain logs when an epoch opens.

## Leaderboards

**Hot now (HOT, ranked by H):** BEAM (—), PAXG (—)

**Worth buying (HOT/COOLING, no derivatives caution, by Continuation):** PAXG (0.46), BEAM (0.33)

**Best this year**

| # | By 1-year return | 1y | By YTD | YTD |
|---|---|---|---|---|
| 1 | NEAR | +77.1% | ADI | +448.3% |
| 2 | XAUt | -11.2% | NEAR | +109.2% |
| 3 | PAXG | -11.5% | SHFL | +10.2% |
| 4 | SHFL | -25.5% | XAUt | -13.5% |
| 5 | UNI | -31.3% | PAXG | -13.9% |
| 6 | PEPE | -33.9% | PEPE | -21.9% |
| 7 | LINK | -42.1% | wTAO | -25.8% |
| 8 | wTAO | -45.0% | UNI | -27.3% |
| 9 | WBTC | -46.2% | LINK | -32.5% |
| 10 | WETH | -50.7% | AAVE | -40.5% |
| 11 | AAVE | -54.5% | WBTC | -43.1% |
| 12 | ENA | -66.5% | WETH | -48.0% |
| 13 |  |  | ENA | -52.6% |

## Track record

`verdict_history` has 69 label changes, each with the price at the call and the full readings. The scorer fills the price 1h, 6h and 24h later from `price_obs`. Hits: a HOT or HOT_STRETCHED call is a hit if the price rose, a COOLING or COOLED call is a hit if it fell.

| Label | Calls | 1h scored / hit rate | 6h | 24h |
|---|---|---|---|---|
| HOT | 2 | 0 / — | 0 / — | 0 / — |
| HOT_STRETCHED | 0 | 0 / — | 0 / — | 0 / — |
| COOLING | 0 | 0 / — | 0 / — | 0 / — |
| COOLED | 0 | 0 / — | 0 / — | 0 / — |

This is a stub until calls age past 1h, 6h and 24h.

## Ingestion, gaps and errors

- 3,888 swaps and 113 LP events in total. 53 open epochs, and 159 price observations.
- Swap source mix (last 2h): graph:v2 33, graph:v3 1,714, rpc:publicnode 60, rpc:tenderly 1,070
- Gaps: 0 recorded, 0 open.
- Errors logged: 0. Most recent:

## Formula interpretation notes

The formulas are implemented as written in Petty_Larceny_Formulas.md. Where the source leaves a detail open, this is the choice made:

- Bins: 40 x 3m ending at calc time. Bin price = close (last canonical trade's USD execution price in the bin); empty bins have no price (never carried forward).
- Canonical trade = one transaction's net economic action on the authoritative pool (legs in one tx collapse; net token flow sets buy/sell; USD = |sum of signed USD|).
- Wake / Current Heat use the 2-minute on-chain pool price observations (price_obs) of the current epoch only.
- Continuation U_P and Price-Advance slopes are log-price per minute (same unit as Channel A's 0.006); Short-Term Fade slopes are per 3-minute bin step, as the formula states.
- Current activity level = median of the latest 4 bins of ln(1+x); reference = the strongest earlier rolling 4-bin median that does not overlap the current window.
- Base/peak: peak = highest cleaned (5-bin Hampel, 3 MAD) price in the packet; base = lowest cleaned price before it. Extension reset: when it fires, base = trough and peak = highest price after the trough.
- Extension stretch anchors (10% -> .08 ...) are applied to D = ln(P/P_base) read as a fraction; 'extreme' = 300%.
- Extension support windows: current = latest 4 bins, prior = the 4 bins before; support counts as insufficient (q = 0) when the two windows hold fewer than 6 canonical trades.
- Ladders: piecewise-linear between anchors; 'extreme -> 1' is placed at 1.5x the last named anchor; Exhaustion r_B '.60+ -> .89 -> 1' runs .89 at .60 to 1 at 1.0.
- Pace Ignition: bin centres mapped to t in [-1, 1] (1 unit = 1 h); losses are sums of squared residuals.
- Buy Juice / Liquidity Deep Check: M = GMGN market cap (latest observation, provenance kept), L = authoritative pool USD value from on-chain reserves. Blocks are built from the newest 300 canonical trades, oldest block first; only the newest block may be partial. Block significance uses that block's N_i+; per-block dt = first-to-last trade seconds. Maintenance mu = mean X of the newest two blocks vs the older blocks; Current Feed F = 1.0/0.6 weighted X of the newest two blocks. Aggregate N+ = max(sum B - sum S, 0) over non-stale blocks.
- Liquidity pulled (LP) for Deep Check uses decoded Mint/Burn USD: net removed = max(0, burns - mints) per horizon.
- Verdict precedence: UNTRUSTED > NO_DATA (≥ 5 of 9 readings UNRESOLVED) > COOLED > HOT_STRETCHED > COOLING > HOT. Anything else gets **WAIT**, a label from the shared shape, with the reason stated.
- UNTRUSTED also covers security that isn't PASS (spec: missing security evidence can't become trusted). Liquidity pulled = net LP burns minus mints in USD over the last 24h, out of current liquidity plus that amount.
- Derivatives: direction uses the 1h comparison for the verdict, with 24h also reported. OI history only exists from our own 5-minute polls (Hyperliquid serves no OI history), so the 24h OI comparison is UNRESOLVED until 24h of polls exist. Funding z uses Hyperliquid's hourly `fundingHistory` over 7 days and needs at least 5 days of it.

## How it runs

The VPS runs one process, `src/run.py`, inside tmux session `eth-trading`. A shell loop restarts it 15 seconds after a crash. Because there is only one process, each source has one rate budget:

| Source | Budget |
|---|---|
| GMGN | 1.2 s pacing, honours `X-RateLimit-Reset` |
| Graph | 1 req/s |
| publicnode | 2/s |
| Tenderly public | 2/s |
| BlockPI public | 1/s |
| drpc | 1/s |
| GoPlus | 1 batch call per 25 s |
| Hyperliquid | 0.5/s |

| Job | Every | What it does |
|---|---|---|
| derivs | 5 min | Hyperliquid `metaAndAssetCtxs` for pot tokens and majors (ETH and BTC always). Hourly, also backfills 7d of `fundingHistory` and 26h of 1h candles |
| pot | 1 h | 12 GMGN rankings, then a factory scan for new pools, factory-verified pool resolution, 24h stats, GoPlus (gate-passers and incumbents only), Picker, rotation, and epochs for the pot and majors |
| tracking + signals | 2 min | `eth_getLogs` for Swap/Mint/Burn on every open epoch (Uniswap v2, Uniswap v3, PancakeSwap v3) and a 2-minute on-chain price and reserve observation, then readings, verdicts, `out/verdicts.json`, `out/leaderboards.json`, `verdict_history` and the scorer |
| yearperf | 6 h | `tokenDayData` for 365 days, giving 7d/30d/90d/1y/YTD returns for the pot and majors |

**Ingestion change from step 1.** With 50+ pools, polling swaps through the subgraph would break the 3,300 queries/day Graph budget. Tracking is now **on-chain first**, through free public RPCs. The Uniswap subgraphs are the fallback for Uniswap pools. PancakeSwap has no fallback, so an RPC outage there leaves a gap row. Graph now does only discovery stats and year data, at about 40–50 queries an hour.

**Cursors and gaps** are unchanged from step 1. Each stream (`swap|mint|burn:<epoch_id>`) keeps a durable `(block, log_index)` cursor, and rows are keyed by `(chain, tx_hash, log_index)`. A new epoch backfills 2h, so the 120m readings packet is full immediately. Failures write open `gaps` rows that close when the range is backfilled.

**Verification.**
- *Uniswap decoder (step 1):* 288 swaps and 6 LP events decoded identically to the subgraph.
- *PancakeSwap v3 Swap decoder (7 data words, with `protocolFeesToken0/1`):* checked against the actual ERC-20 Transfer amounts in each transaction receipt. 38 of 38 transaction groups matched to the raw integer unit, and the Uniswap v3 control matched 40 of 40.
- *Event topics:* the PancakeSwap v3 Swap and Uniswap v3 Burn topics were read from real receipts. PancakeSwap Mint/Burn use the Uniswap v3 event signatures.
- *Pool state:* live prices agree across all three venues (WETH ≈ $1,556 on each).
- *Cursor resume after the step-2 restart:* WETH, UNI and LINK continued from their exact pre-stop cursor (for example WETH 26559112 → next swap 26559113), with 0 duplicates and 0 open gaps.

## Known limits

- **Uniswap v4.** GMGN lists some tokens whose liquidity sits on Uniswap v4. v4 isn't an approved venue in the spec, so those tokens show "no approved authoritative pool" and stay out.
- **USD prices.** Stablecoins count as $1. WETH uses the Hyperliquid ETH mark (fresh within 15 minutes). Bin prices are trade execution prices, so the pool fee is included.
- **Market cap (M)** comes from GMGN's latest observation. Majors usually have none, so Buy Juice and Liquidity Deep Check are UNRESOLVED for them.
- **OI history** exists only from our own 5-minute polls, so the 24h OI direction stays UNRESOLVED until 24h of polls exist.
- **The pot job** blocks the 2-minute cycle for about 4 minutes once an hour (single process, shared budgets). No data is lost, because the cursors catch up on the next cycle.
- **Uniswap API quotes.** There's no Uniswap API key, so every action is `null` with the reason stated.

## Stop / restart / inspect

```bash
ssh -i /Applications/js-practice/driftline-aws.pem ubuntu@16.192.212.67
cd ~/hubx/eth-trading
./stop.sh                  # clean stop (SIGINT, then kill the tmux session)
./start.sh                 # start; cursors resume from data/eth.db
tmux attach -t eth-trading # watch live (detach: Ctrl-b d)
tail -f logs/collector.log # job log; logs/restarts.log lists crash restarts
python3 src/report.py      # regenerate this report
```

To start from scratch, stop the collectors and then delete `data/eth.db*`. Only the database holds state.

