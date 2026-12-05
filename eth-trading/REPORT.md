# eth-trading — pot discovery + signals (Uniswap v2/v3/v4, PancakeSwap v3)

Generated 2026-12-05 08:53 UTC from `data/eth.db` (300.5 MB) and `out/`. Ethereum mainnet, read-only, no wallets. Verdicts refresh every 2 minutes in `out/verdicts.json`.

## Pot

- **Size: 144 active** (+0 held as untrusted for diagnosis). The target is 150, the soft minimum 100 and the hard maximum 200.
- **Sources.** GMGN `/v1/market/rank` run 14 at 2026-12-05 08:39 UTC made 12/12 ranking calls (5m/1h/6h/24h × volume/swaps/price change, top 100 each, filter `not_honeypot`), giving **223 unique tokens** with full provenance in `gmgn_obs`. GMGN only nominates tokens. Each pool is proven on-chain through the approved factories (Uniswap v2, Uniswap v3 at 100/500/3000/10000, PancakeSwap v3 at 100/500/2500/10000) against WETH, USDC, USDT and DAI, with `factory()` and `token0()` checked on the pool itself. Uniswap v4 pools come from the singleton PoolManager's `Initialize` events (native ETH also counts as a quote): the PoolId must hash from its own key (currency0, currency1, fee, tickSpacing, hooks) and the canonical StateView must return live state for it.
- **Authoritative pools by venue:** pcs_v3 2, v2 45, v3 61, v4 36.
- **Lanes:** normal 144. Fresh-pool factory events seen: 19 (scanned from PairCreated/PoolCreated). Only pools whose token is also in the current GMGN set, and that are its first credible liquid WETH/stable market, can enter the Fresh lane.
- **GoPlus security** (12h cache): PASS 128, FAIL 7, UNRESOLVED 33. An UNRESOLVED token can sit in the pot, but its verdict is UNTRUSTED until GoPlus answers.
- **Uniswap v4:** 157,097 indexed pools with an approved quote side (38,318 with a hook). In the pot, 36 tokens use a v4 authoritative pool, 1 of them with a custom hook. A hooked pool is chosen only when the token has no usable hook-free pool, and its verdict is UNTRUSTED ("custom hook"): hook code is unknown, so it fails closed.
- **Majors (benchmarks, outside the count):** ETH=WETH (v3 vs USDC), BTC=WBTC (v3 vs WETH), GOLD=PAXG (v2 vs WETH), GOLD=XAUt (v3 vs USDT). Pegged/wrapped copies grouped under their underlying this run: tBTC→BTC, rETH→ETH, weETH→ETH, cbBTC→BTC, cirBTC→BTC.

### Picker (run 14)

144 of 232 candidates pass and 88 fail. normal fail 88, normal pass 144.

| Fail reason | Tokens |
|---|---|
| txns24<100 | 75 |
| no approved authoritative pool | 10 |
| liq<5k | 7 |
| security FAIL | 2 |

Gates (original Petty Larceny Picker): Normal requires authoritative liquidity ≥ $5k, ≥ 100 transactions in 24h, a usable price and a valid approved authoritative pool. Fresh requires pool age > 20 min, ≥ 50 transactions and liquidity ≥ $3k. No volume floor in either lane. GoPlus security and factory pool-authority checks apply to both. Liquidity is the authoritative pool's on-chain reserves. Transactions are 24h Swap events summed over the token's measured approved pools (Uniswap counted exactly up to 200 per pool via the subgraph, PancakeSwap via eth_getLogs).

Rotation events so far: entered 184, removed 40, untrusted 1. Rules: entrants must beat the weakest removable incumbent by ×1.25 + 0.25 in GMGN score, minimum residence is 2.5h, and removal is immediate for honeypot/sell failure, an invalid pool, an unusable price or a liquidity collapse (< 25% of entry). Normal removal happens after 3 runs absent from GMGN, 6h without meaningful swaps or 2 liquidity failures.

## Current verdicts (2026-12-05T08:52:16Z)

Labels: **UNTRUSTED** 58, **NO_DATA** 45, **WAIT** 38, **HOT** 6, **COOLED** 1.

| Token | Kind | Label | Reason | H (wake) | Cont. | Exh. | Ext. | Fade | Pace | BJ | LD | Perp 1h | Funding |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| SKY | pot | HOT | Continuation positive (0.44), no Exhaustion | 0.03 | 0.44 | 0.00 | 0.00 | — | 0.01 | — | 0.11 | FLAT | NEUTRAL |
| HYPER | pot | HOT | Continuation positive (0.34), no Exhaustion | 0.19 | 0.34 | 0.02 | 0.02 | — | 0.02 | 0.11 | 0.21 | FLAT | NEUTRAL |
| TEL | pot | HOT | Continuation positive (0.57), no Exhaustion; thin pool: pool is $74.5k; keep buys under ~$2k to stay under 2% impact | 0.07 | 0.57 | 0.00 | 0.00 | — | 0.05 | — | 0.06 | NO_PERP | — |
| KURO | pot | HOT | Wake promoted (H 0.00), no Exhaustion; thin pool: pool is $28k; keep buys under ~$260 to stay under 2% impact | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.50 | NO_PERP | — |
| PQE | pot | HOT | Wake promoted (H 0.74), no Exhaustion; thin pool: pool is $7.1k; keep buys under ~$69 to stay under 2% impact | 0.74 | — | 0.04 | 0.08 | — | 0.00 | — | 0.36 | NO_PERP | — |
| KITE | pot | HOT | Continuation positive (0.58), no Exhaustion | — | 0.58 | 0.00 | 0.00 | — | 0.01 | — | 0.10 | NO_PERP | — |
| MEME | pot | COOLED | perp NEW_SHORTS over 1h with price -1.2% | 0.00 | 0.00 | 0.17 | 0.06 | — | 0.00 | 0.00 | 0.11 | NEW_SHORTS | CROWDED_SHORT |
| WETH | major | WAIT | no Wake, no Continuation: nothing to act on | 0.01 | 0.02 | 0.00 | 0.00 | — | 0.00 | — | — | FLAT | NEUTRAL |
| WBTC | major | WAIT | no Wake, no Continuation: nothing to act on | 0.03 | 0.11 | 0.00 | 0.00 | — | 0.01 | — | — | FLAT | NEUTRAL |
| PAXG | major | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.04 | 0.00 | 0.00 | — | 0.00 | — | 0.29 | FLAT | NEUTRAL |
| XAUt | major | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.11 | NO_PERP | — |
| UNI | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.17 | FLAT | NEUTRAL |
| AAVE | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.01 | 0.00 | 0.00 | — | 0.00 | — | 0.15 | FLAT | NEUTRAL |
| LINK | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.02 | 0.13 | 0.00 | 0.00 | — | 0.03 | — | 0.11 | FLAT | NEUTRAL |
| ENA | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.01 | 0.01 | 0.00 | 0.00 | — | 0.00 | — | 0.14 | FLAT | NEUTRAL |
| STRK | pot | WAIT | no Wake, no Continuation: nothing to act on; thin pool: pool is $54.3k; keep buys under ~$1.1k to stay under 2% impact | 0.04 | 0.00 | 0.00 | 0.01 | — | 0.00 | 0.00 | 0.03 | NEW_LONGS | NEUTRAL |
| ONDO | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.01 | — | 0.00 | 0.00 | — | 0.00 | — | 0.14 | FLAT | NEUTRAL |
| SPX | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.01 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.47 | FLAT | NEUTRAL |
| BEAM | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.02 | — | 0.29 | NO_PERP | — |
| NPC | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.50 | NO_PERP | — |
| QANX | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.08 | — | 0.02 | 0.01 | — | 0.00 | — | 0.26 | NO_PERP | — |
| SNOWMOON | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.03 | 0.27 | 0.00 | 0.00 | — | 0.00 | — | 0.26 | NO_PERP | — |
| ETHFI | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.11 | FLAT | NEUTRAL |
| ZAMA | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.11 | NO_PERP | — |
| ICP | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.05 | 0.00 | 0.00 | — | 0.00 | — | 0.32 | NEW_LONGS | NEUTRAL |
| puppies | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.02 | — | 0.07 | 0.01 | — | 0.00 | — | 0.69 | NO_PERP | — |
| PENDLE | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.02 | — | 0.00 | 0.00 | — | 0.00 | 0.01 | 0.18 | FLAT | NEUTRAL |
| REKT | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.42 | NO_PERP | — |
| OHM | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.23 | NO_PERP | — |
| Mog | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.70 | NO_PERP | — |
| Neiro | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.02 | — | 0.65 | SHORT_COVERING | NEUTRAL |
| ASTEROID | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.01 | — | — | — | — | 0.00 | 0.00 | 0.80 | NO_PERP | — |
| ZRO | pot | WAIT | no Wake, no Continuation: nothing to act on; thin pool: pool is $39.4k; keep buys under ~$610 to stay under 2% impact | 0.10 | — | 0.00 | 0.00 | — | 0.00 | — | 0.04 | FLAT | CROWDED_SHORT |
| Yee | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.66 | NO_PERP | — |
| AMP | pot | WAIT | no Wake, no Continuation: nothing to act on; thin pool: pool is $35.8k; keep buys under ~$330 to stay under 2% impact | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.13 | NO_PERP | — |
| XCN | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.20 | NO_PERP | — |
| BANANA | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.62 | FLAT | NEUTRAL |
| POWR | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.33 | NO_PERP | — |
| MANYU | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.01 | — | 0.00 | 0.00 | — | 0.00 | — | 0.74 | NO_PERP | — |
| ATH | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.13 | NO_PERP | — |
| AURORA | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.18 | NO_PERP | — |
| CTM | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.42 | NO_PERP | — |
| INX | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.19 | NO_PERP | — |
| FUN | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.19 | 0.00 | 0.00 | — | 0.00 | — | 0.22 | NO_PERP | — |
| CON | pot | WAIT | no Wake, no Continuation: nothing to act on | — | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.66 | NO_PERP | — |
| RAIL | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.03 | — | — | — | — | 0.00 | — | 0.51 | NO_PERP | — |
| wTAO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.67 | NO_PERP | — |
| LIT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.12 | FLAT | NEUTRAL |
| TRAC | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.15 | NO_PERP | — |
| SHFL | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.46 | NO_PERP | — |
| DOGE | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.97 | FLAT | NEUTRAL |
| FLOKI | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.04 | — | — | — | — | 0.00 | — | 0.43 | FLAT | CROWDED_SHORT |
| SSV | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.05 | — | — | — | — | 0.00 | — | 0.25 | NO_PERP | — |
| SUPER | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.43 | FLAT | CROWDED_SHORT |
| HEZ | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.65 | NO_PERP | — |
| SHIB | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.08 | FLAT | CROWDED_SHORT |
| TOKEN | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.70 | NO_PERP | — |
| HEX | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.05 | — | — | — | — | 0.00 | — | 0.28 | NO_PERP | — |
| M87 | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.01 | — | — | — | — | 0.00 | — | 0.65 | NO_PERP | — |
| wojak | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.01 | — | — | — | — | 0.00 | — | 0.54 | NO_PERP | — |
| ELON | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.79 | NO_PERP | — |
| ENS | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.01 | — | — | — | — | 0.00 | — | 0.21 | FLAT | NEUTRAL |
| AIOZ | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.10 | — | — | — | — | 0.00 | — | 0.39 | NO_PERP | — |
| Metis | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.44 | NO_PERP | — |
| ANYONE | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.43 | NO_PERP | — |
| zc | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $58.7k; keep buys under ~$570 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.75 | NO_PERP | — |
| APU | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.73 | NO_PERP | — |
| GRT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $94k; keep buys under ~$950 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.13 | NO_PERP | — |
| ORBS | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.26 | NO_PERP | — |
| KCS | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.03 | — | — | — | — | 0.00 | — | 0.24 | NO_PERP | — |
| PNDC | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $26.9k; keep buys under ~$120 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.24 | NO_PERP | — |
| STORJ | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $36.3k; keep buys under ~$340 to stay under 2% impact | 0.03 | — | — | — | — | 0.00 | — | 0.30 | NO_PERP | — |
| ANDY | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.01 | — | — | — | — | 0.00 | — | 0.72 | NO_PERP | — |
| POL | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $24.8k; keep buys under ~$1.1k to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.05 | FLAT | NEUTRAL |
| POPO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $15.5k; keep buys under ~$150 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.48 | NO_PERP | — |
| KISHU | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.73 | NO_PERP | — |
| $PAAL | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.72 | NO_PERP | — |
| RIO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $52.7k; keep buys under ~$790 to stay under 2% impact | 0.01 | — | — | — | — | 0.00 | — | 0.40 | NO_PERP | — |
| TAC | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...); thin pool: pool is $43.3k; keep buys under ~$1.3k to stay under 2% impact | — | — | — | — | — | 0.00 | — | 0.31 | NO_PERP | — |
| ZIK | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.30 | NO_PERP | — |
| ATOS | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...); thin pool: pool is $14.8k; keep buys under ~$1.3k to stay under 2% impact | — | — | — | — | — | 0.00 | — | 0.02 | NO_PERP | — |
| FOLD | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.42 | NO_PERP | — |
| WLD | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.07 | UNRESOLVED | UNRESOLVED |
| STOCKER | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...); thin pool: pool is $17.5k; keep buys under ~$160 to stay under 2% impact | — | — | — | — | — | 0.00 | — | 0.21 | NO_PERP | — |
| RAVE | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...); thin pool: pool is $63.8k; keep buys under ~$760 to stay under 2% impact | — | — | — | — | — | 0.00 | — | 0.16 | NO_PERP | — |
| ADS | pot | NO_DATA | 5 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.40 | NO_PERP | — |
| CFG | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.16 | NO_PERP | — |
| ANON | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.90 | NO_PERP | — |
| IMD | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.58 | NO_PERP | — |
| SPK | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.14 | NO_PERP | — |
| PEPE | pot | UNTRUSTED | pool epoch changed 12.6h ago | 0.01 | — | 0.00 | 0.00 | — | 0.00 | — | 0.40 | FLAT | CROWDED_SHORT |
| QNT | pot | UNTRUSTED | pool epoch changed 0.2h ago | — | 0.22 | 0.00 | 0.00 | — | 0.00 | — | 0.03 | NO_PERP | — |
| NEAR | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | 0.15 | 0.00 | 0.00 | — | 0.00 | — | 0.29 | FLAT | CROWDED_SHORT |
| WPEARL | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.60 | NO_PERP | — |
| RLB | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.44 | NO_PERP | — |
| ADI | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.01 | 0.00 | 0.08 | NO_PERP | — |
| SPCXon | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.57 | NO_PERP | — |
| RNDR | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.01 | — | 0.00 | 0.00 | — | 0.00 | — | 0.11 | NO_PERP | — |
| FIDD | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.57 | NO_PERP | — |
| FET | pot | UNTRUSTED | pool epoch changed 0.2h ago | — | — | — | — | — | 0.00 | — | 0.25 | FLAT | NEUTRAL |
| NAORIS | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.01 | — | 0.00 | 0.00 | — | 0.00 | — | 0.10 | NO_PERP | — |
| COMP | pot | UNTRUSTED | pool epoch changed 5.8h ago | 0.09 | — | 0.01 | 0.00 | — | 0.00 | 0.00 | 0.30 | FLAT | NEUTRAL |
| CRV | pot | UNTRUSTED | pool epoch changed 0.2h ago | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.13 | NEW_LONGS | CROWDED_SHORT |
| MORPHO | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $68.6k; keep buys under ~$2.1k to stay under 2% impact | 0.00 | — | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.06 | FLAT | CROWDED_SHORT |
| INJ | pot | UNTRUSTED | pool epoch changed 0.2h ago | — | — | — | — | — | 0.00 | — | 0.15 | FLAT | CROWDED_SHORT |
| CHIP | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $64.3k; keep buys under ~$610 to stay under 2% impact | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.71 | FLAT | NEUTRAL |
| SUSHI | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $69.8k; keep buys under ~$670 to stay under 2% impact | 0.03 | — | — | — | — | 0.00 | — | 0.19 | NEW_LONGS | CROWDED_SHORT |
| FORT | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.01 | — | — | — | — | 0.00 | — | 0.32 | NO_PERP | — |
| XYO | pot | UNTRUSTED | pool epoch changed 0.2h ago | — | — | — | — | — | 0.00 | — | 0.17 | NO_PERP | — |
| EUL | pot | UNTRUSTED | pool epoch changed 0.2h ago | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.27 | NO_PERP | — |
| APEX | pot | UNTRUSTED | pool epoch changed 6.8h ago | 0.03 | 0.14 | 0.02 | 0.01 | — | 0.00 | 0.00 | 0.09 | FLAT | NEUTRAL |
| NEXO | pot | UNTRUSTED | pool epoch changed 6.8h ago | 0.02 | — | — | — | — | 0.00 | — | 0.20 | NO_PERP | — |
| ZCHF | pot | UNTRUSTED | pool epoch changed 5.8h ago | 0.00 | — | — | — | — | 0.00 | — | 0.56 | NO_PERP | — |
| CAW | pot | UNTRUSTED | pool epoch changed 5.8h ago | 0.00 | — | — | — | — | 0.00 | — | 0.72 | NO_PERP | — |
| APE | pot | UNTRUSTED | liquidity removal of UNRESOLVED size in last 24h; thin pool: pool is $40.2k; keep buys under ~$14 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.18 | FLAT | NEUTRAL |
| PLUME | pot | UNTRUSTED | pool epoch changed 0.2h ago; thin pool: pool is $32.9k; keep buys under ~$31 to stay under 2% impact | — | — | — | — | — | 0.00 | — | 0.13 | NO_PERP | — |
| BGB | pot | UNTRUSTED | pool epoch changed 3.7h ago | 0.00 | — | — | — | — | 0.00 | — | 0.09 | NO_PERP | — |
| DODO | pot | UNTRUSTED | pool epoch changed 3.7h ago; thin pool: pool is $87.2k; keep buys under ~$860 to stay under 2% impact | 0.01 | — | — | — | — | 0.00 | — | 0.22 | NO_PERP | — |
| MOCA | pot | UNTRUSTED | pool epoch changed 3.7h ago | 0.00 | — | — | — | — | 0.00 | — | 0.32 | NO_PERP | — |
| XPR | pot | UNTRUSTED | pool epoch changed 3.7h ago; thin pool: pool is $69k; keep buys under ~$2.7k to stay under 2% impact | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.18 | NO_PERP | — |
| DEXE | pot | UNTRUSTED | pool epoch changed 3.7h ago | 0.05 | — | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.17 | NO_PERP | — |
| PROMPT | pot | UNTRUSTED | pool epoch changed 2.7h ago | 0.00 | — | — | — | — | 0.01 | — | 0.34 | NO_PERP | — |
| TRX | pot | UNTRUSTED | pool epoch changed 2.7h ago | 0.00 | — | — | — | — | 0.00 | — | 0.31 | FLAT | NEUTRAL |
| MNT | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $10.5k; keep buys under ~$200 to stay under 2% impact | 0.07 | 0.00 | 0.01 | 0.01 | — | 0.00 | 0.00 | 0.01 | FLAT | NEUTRAL |
| LEAN | pot | UNTRUSTED | pool epoch changed 1.7h ago; thin pool: pool is $7.5k; keep buys under ~$73 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.96 | NO_PERP | — |
| DEXT | pot | UNTRUSTED | pool epoch changed 1.7h ago | 0.00 | — | — | — | — | 0.00 | — | 0.48 | NO_PERP | — |
| EIGEN | pot | UNTRUSTED | pool epoch changed 0.7h ago | 0.00 | — | — | — | — | 0.00 | — | 0.15 | UNRESOLVED | NEUTRAL |
| NYM | pot | UNTRUSTED | pool epoch changed 0.7h ago; thin pool: pool is $87.4k; keep buys under ~$2.7k to stay under 2% impact | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.46 | NO_PERP | — |
| Cake | pot | UNTRUSTED | pool epoch changed 0.7h ago | 0.00 | — | — | — | — | 0.00 | — | 0.41 | UNRESOLVED | NEUTRAL |
| RPL | pot | UNTRUSTED | pool epoch changed 0.7h ago | 0.01 | — | — | — | — | 0.00 | — | 0.33 | NO_PERP | — |
| mUSD | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | 0.00 | 0.00 | 0.00 | — | 0.00 | 0.33 | 0.76 | NO_PERP | — |
| NVDAon | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | — | — | — | 0.00 | — | 0.30 | NO_PERP | — |
| H | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.20 | NO_PERP | — |
| ARB | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $19.6k; keep buys under ~$400 to stay under 2% impact | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.06 | UNRESOLVED | UNRESOLVED |
| frxUSD | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $8k; keep buys under ~$5k to stay under 2% impact | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.09 | NO_PERP | — |
| USUAL | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | 0.39 | 0.00 | 0.00 | — | 0.04 | — | 0.34 | UNRESOLVED | UNRESOLVED |
| W | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $62.6k; keep buys under ~$1.7k to stay under 2% impact | — | — | — | — | — | 0.00 | — | 0.26 | UNRESOLVED | UNRESOLVED |
| WLFI | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.14 | UNRESOLVED | UNRESOLVED |
| STRCx | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $57.8k; keep buys under ~$600 to stay under 2% impact | — | — | — | — | — | 0.00 | — | 0.13 | NO_PERP | — |
| DRV | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | — | — | — | 0.00 | — | 0.23 | NO_PERP | — |
| NIL | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | — | — | — | 0.00 | — | 0.35 | UNRESOLVED | UNRESOLVED |
| TRIA | pot | UNTRUSTED | pool epoch changed 0.2h ago | — | — | — | — | — | 0.00 | — | 0.32 | NO_PERP | — |
| SYRUP | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | — | — | — | 0.00 | — | 0.34 | UNRESOLVED | UNRESOLVED |
| FLUID | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | — | — | — | 0.00 | — | 0.44 | NO_PERP | — |
| GWEI | pot | UNTRUSTED | custom hook 0xbb10beffcae36fbde7869ab3c3be37b24cc910c4 (unknown hook logic; pool authority not established) | — | — | 0.00 | 0.00 | — | 0.00 | — | 0.28 | NO_PERP | — |
| RARE | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $59.5k; keep buys under ~$580 to stay under 2% impact | — | — | — | — | — | 0.00 | — | 0.25 | NO_PERP | — |
| VSN | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | — | — | — | — | — | 0.00 | — | 0.43 | NO_PERP | — |
| HUNT | pot | UNTRUSTED | pool epoch changed 0.2h ago | — | — | — | — | — | 0.00 | — | 0.53 | NO_PERP | — |

Trust is security (GoPlus) + pool authority (approved factory, or verified v4 PoolId without a custom hook) + pool stability (no > 25% net liquidity pull in 24h, no pool change in 24h). Pool size is not a trust criterion.

### Thin pools (32)

Pools under $100k keep their normal verdict and get a warning with the largest buy that keeps estimated price impact under 2%. The size comes from on-chain quotes of the pool itself (V2 router, QuoterV2, PancakeSwap QuoterV2, V4Quoter) for a ladder from $5 to $20k, measured against a $1 quote so the pool fee cancels out. It's refreshed every 10 minutes.

| Token | Label | Venue | Pool liquidity | Max buy (< 2% impact) | Basis |
|---|---|---|---|---|---|
| PQE | HOT | v2 | $7,076 | $69 | UniswapV2Router02.getAmountsOut |
| LEAN | UNTRUSTED | v2 | $7,474 | $73 | UniswapV2Router02.getAmountsOut |
| frxUSD | UNTRUSTED | v4 | $7,965 | $5,000 | Uniswap V4Quoter |
| MNT | UNTRUSTED | v3 | $10,513 | $200 | Uniswap QuoterV2 |
| ATOS | NO_DATA | v4 | $14,844 | $1,300 | Uniswap V4Quoter |
| POPO | NO_DATA | v2 | $15,536 | $150 | UniswapV2Router02.getAmountsOut |
| STOCKER | NO_DATA | v3 | $17,471 | $160 | Uniswap QuoterV2 |
| ARB | UNTRUSTED | v3 | $19,572 | $400 | Uniswap QuoterV2 |
| POL | NO_DATA | v3 | $24,773 | $1,100 | Uniswap QuoterV2 |
| PNDC | NO_DATA | v3 | $26,867 | $120 | Uniswap QuoterV2 |
| KURO | HOT | v2 | $28,027 | $260 | UniswapV2Router02.getAmountsOut |
| PLUME | UNTRUSTED | v4 | $32,852 | $31 | Uniswap V4Quoter |
| AMP | WAIT | v2 | $35,821 | $330 | UniswapV2Router02.getAmountsOut |
| STORJ | NO_DATA | v2 | $36,292 | $340 | UniswapV2Router02.getAmountsOut |
| ZRO | WAIT | v3 | $39,391 | $610 | Uniswap QuoterV2 |
| APE | UNTRUSTED | v3 | $40,197 | $14 | Uniswap QuoterV2 |
| TAC | NO_DATA | v4 | $43,273 | $1,300 | Uniswap V4Quoter |
| RIO | NO_DATA | v3 | $52,663 | $790 | Uniswap QuoterV2 |
| STRK | WAIT | v3 | $54,306 | $1,100 | Uniswap QuoterV2 |
| STRCx | UNTRUSTED | v4 | $57,823 | $600 | Uniswap V4Quoter |
| zc | NO_DATA | v2 | $58,659 | $570 | UniswapV2Router02.getAmountsOut |
| RARE | UNTRUSTED | v4 | $59,467 | $580 | Uniswap V4Quoter |
| W | UNTRUSTED | v4 | $62,598 | $1,700 | Uniswap V4Quoter |
| RAVE | NO_DATA | v4 | $63,808 | $760 | Uniswap V4Quoter |
| CHIP | UNTRUSTED | v3 | $64,283 | $610 | Uniswap QuoterV2 |
| MORPHO | UNTRUSTED | v3 | $68,584 | $2,100 | Uniswap QuoterV2 |
| XPR | UNTRUSTED | v3 | $68,976 | $2,700 | Uniswap QuoterV2 |
| SUSHI | UNTRUSTED | v2 | $69,845 | $670 | UniswapV2Router02.getAmountsOut |
| TEL | HOT | v3 | $74,535 | $2,000 | Uniswap QuoterV2 |
| DODO | UNTRUSTED | v2 | $87,208 | $860 | UniswapV2Router02.getAmountsOut |
| NYM | UNTRUSTED | v3 | $87,424 | $2,700 | Uniswap QuoterV2 |
| GRT | NO_DATA | v2 | $93,979 | $950 | UniswapV2Router02.getAmountsOut |

Action: HOT and COOLING tokens would carry a read-only Uniswap API quote ($1,000 USDC → token). **There's no `UNISWAP_API_KEY` in the Keychain or in the HQ env files**, so every action is `null` with `action_status: "quote unavailable: no API key"`.

## Unresolved states

| Reading | Why | Tokens |
|---|---|---|
| buy_juice | fewer than two non-stale blocks | 59 |
| wake | 3 observations in 40m (need >= 5) | 42 |
| current_heat | 3 observations in 40m (need >= 5) | 42 |
| continuation | 2 priced bins in last 24m (need >= 4) | 14 |
| continuation | 3 priced bins in last 24m (need >= 4) | 12 |
| continuation | only 3/40 bins have trades (price) | 12 |
| short_term_fade | only 3/40 bins have trades (price) | 12 |
| extension | only 3/40 bins have trades (price) | 12 |
| exhaustion | only 3/40 bins have trades (price) | 12 |
| continuation | only 10/40 bins have trades (price) | 10 |
| short_term_fade | only 10/40 bins have trades (price) | 10 |
| extension | only 10/40 bins have trades (price) | 10 |
| exhaustion | only 10/40 bins have trades (price) | 10 |
| continuation | only 9/40 bins have trades (price) | 9 |
| short_term_fade | only 9/40 bins have trades (price) | 9 |
| extension | only 9/40 bins have trades (price) | 9 |
| exhaustion | only 9/40 bins have trades (price) | 9 |
| short_term_fade | priced bins prior=2/8 current=1/4 | 9 |
| continuation | only 2/40 bins have trades (price) | 8 |
| short_term_fade | only 2/40 bins have trades (price) | 8 |
| extension | only 2/40 bins have trades (price) | 8 |
| exhaustion | only 2/40 bins have trades (price) | 8 |
| continuation | 1 priced bins in last 24m (need >= 4) | 7 |
| continuation | only 7/40 bins have trades (price) | 7 |
| short_term_fade | only 7/40 bins have trades (price) | 7 |

UNRESOLVED is never treated as positive or trusted. The 2-minute price observations (`price_obs`) started with this deployment, so Wake and Current Heat need 40 minutes of them before they can resolve. The 120m trade packet is backfilled 2h from on-chain logs when an epoch opens.

## Leaderboards

**Hot now (HOT, ranked by H):** PQE (0.74), HYPER (0.19), TEL (0.07), SKY (0.03), KURO (0.00), KITE (—)

**Worth buying (HOT/COOLING, no derivatives caution, by Continuation):** KITE (0.58), TEL (0.57), SKY (0.44), HYPER (0.34), KURO (—), PQE (—)

**Best this year**

| # | By 1-year return | 1y | By YTD | YTD |
|---|---|---|---|---|
| 1 | ASTEROID | +8408.4% | ASTEROID | +8731.1% |
| 2 | DODO | +70.4% | ADI | +444.9% |
| 3 | NEAR | +67.8% | DODO | +99.5% |
| 4 | QNT | +28.8% | NEAR | +86.3% |
| 5 | MORPHO | +5.6% | QNT | +67.6% |
| 6 | RLB | -4.2% | MORPHO | +18.6% |
| 7 | ZCHF | -5.6% | INJ | +18.4% |
| 8 | BEAM | -6.6% | BEAM | +12.6% |
| 9 | TRX | -9.3% | SHFL | +8.2% |
| 10 | INJ | -9.9% | M87 | -4.6% |
| 11 | XAUt | -10.6% | ZCHF | -7.0% |
| 12 | PAXG | -10.7% | NPC | -7.0% |
| 13 | SHFL | -18.3% | TRX | -8.7% |
| 14 | SKY | -18.8% | XAUt | -13.3% |
| 15 | HEZ | -20.3% | PAXG | -13.3% |
| 16 | M87 | -22.1% | RNDR | -16.7% |
| 17 | UNI | -30.7% | RLB | -17.8% |
| 18 | NPC | -31.6% | HEZ | -18.2% |
| 19 | RNDR | -33.1% | ANDY | -25.8% |
| 20 | Yee | -34.1% | SKY | -26.7% |
| 21 | QANX | -34.4% | PEPE | -30.9% |
| 22 | PEPE | -36.2% | LEAN | -31.7% |
| 23 | KISHU | -37.8% | QANX | -32.0% |
| 24 | OHM | -38.1% | UNI | -32.6% |
| 25 | PNDC | -44.5% | wTAO | -33.6% |

## Track record

`verdict_history` has 1839 label changes, each with the price at the call and the full readings. The scorer fills the price 1h, 6h and 24h later from `price_obs`. Hits: a HOT or HOT_STRETCHED call is a hit if the price rose, a COOLING or COOLED call is a hit if it fell.

| Label | Calls | 1h scored / hit rate | 6h | 24h |
|---|---|---|---|---|
| HOT | 267 | 234 / +51.7% | 71 / +33.8% | 0 / — |
| HOT_STRETCHED | 1 | 1 / +100.0% | 1 / +100.0% | 0 / — |
| COOLING | 3 | 2 / +100.0% | 1 / +100.0% | 0 / — |
| COOLED | 75 | 74 / +71.6% | 67 / +40.3% | 0 / — |

This is a stub until calls age past 1h, 6h and 24h.

## Ingestion, gaps and errors

- 33,414 swaps and 891 LP events in total. 148 open epochs, and 37,421 price observations.
- Swap source mix (last 2h): rpc:publicnode 3,367, rpc:tenderly 1,496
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
| Multicall `eth_call` batches | alternate publicnode / Tenderly to share load |
| Hyperliquid | 0.5/s |

| Job | Every | What it does |
|---|---|---|
| derivs | 5 min | Hyperliquid `metaAndAssetCtxs` for pot tokens and majors (ETH and BTC always). Hourly, also backfills 7d of `fundingHistory` and 26h of 1h candles |
| pot | 1 h | 12 GMGN rankings, the incremental Uniswap v4 `Initialize` index, a scan for new pools, pool resolution (factory-verified for v2/v3/PancakeSwap, PoolId-verified for v4, with v4 reserves from the tick map), 24h stats, GoPlus (gate-passers and incumbents only), Picker, rotation, and epochs for the pot and majors |
| tracking + signals | 2 min | `eth_getLogs` for Swap/Mint/Burn on every open epoch (Uniswap v2, Uniswap v3, PancakeSwap v3) and Swap/ModifyLiquidity on the v4 PoolManager by PoolId, plus a 2-minute on-chain price and reserve observation. Then readings, thin-pool sizing (on-chain quotes, every 10 min), verdicts, `out/verdicts.json`, `out/leaderboards.json`, `verdict_history` and the scorer |
| yearperf | 6 h | `tokenDayData` for 365 days, giving 7d/30d/90d/1y/YTD returns for the pot and majors |

**Ingestion change from step 1.** With 50+ pools, polling swaps through the subgraph would break the 3,300 queries/day Graph budget. Tracking is now **on-chain first**, through free public RPCs. The Uniswap subgraphs are the fallback for Uniswap pools. PancakeSwap and Uniswap v4 have no fallback, so an RPC outage there leaves a gap row. Graph now does only discovery stats and year data, at about 40–50 queries an hour.

**Cursors and gaps** are unchanged from step 1. Each stream (`swap|mint|burn:<epoch_id>`) keeps a durable `(block, log_index)` cursor, and rows are keyed by `(chain, tx_hash, log_index)`. A new epoch backfills 2h, so the 120m readings packet is full immediately. Failures write open `gaps` rows that close when the range is backfilled.

**Verification.**
- *Uniswap decoder (step 1):* 288 swaps and 6 LP events decoded identically to the subgraph.
- *PancakeSwap v3 Swap decoder (7 data words, with `protocolFeesToken0/1`):* checked against the actual ERC-20 Transfer amounts in each transaction receipt. 38 of 38 transaction groups matched to the raw integer unit, and the Uniswap v3 control matched 40 of 40.
- *Event topics:* the PancakeSwap v3 Swap and Uniswap v3 Burn topics were read from real receipts. PancakeSwap Mint/Burn use the Uniswap v3 event signatures.
- *Uniswap v4 decoder:* checked like PancakeSwap, against the ERC-20 Transfers into and out of the PoolManager in each receipt. Only transactions whose PoolManager events were all Swaps were used, with deltas summed per currency.
  - All 153 checked transactions matched to the raw integer unit, 0 mismatches: 43 hook-free and 24 hooked transactions on both legs, plus 59 hook-free and 27 hooked native-ETH pools on the ERC-20 leg (native ETH isn't an ERC-20 transfer).
  - The Swap amounts are the swapper's deltas, so they are negated into pool flow.
  - PoolIds recomputed from their keys matched 300 of 300, and all three v4 topics were seen live from the PoolManager.
- *v4 reserves:* the tick map must reproduce the live in-range liquidity exactly. That held for 299 of 300 measured pools; the other one is UNRESOLVED.
- *Pool state:* live prices agree across all three venues (WETH ≈ $1,556 on each).
- *Cursor resume after the step-2 restart:* WETH, UNI and LINK continued from their exact pre-stop cursor (for example WETH 26559112 → next swap 26559113), with 0 duplicates and 0 open gaps.

## Known limits

- **Uniswap v4 discovery is on-chain.** The official v4 subgraph reports indexing errors and refuses entity queries, so pools come from PoolManager `Initialize` events (about 157k pools with an approved quote side). Tenderly serves those over 200k–500k-block ranges.
- **v4 reserves are position principal.** They're computed from the full tick map at the current price, excluding uncollected fees; v2/v3 use `balanceOf`, which includes fees. A pool whose tick map can't reproduce the live in-range liquidity (or needs more than 8,000 bitmap words) has reserves UNRESOLVED.
- **v4 custom hooks fail closed.** Any non-zero hooks address is unknown hook logic. Such a pool is used only when the token has no usable hook-free pool, and the verdict is then UNTRUSTED.
- **The v4 pre-filter.** Spam v4 pools are cut by in-range depth: only the 3 deepest per token get the exact tick-map measurement.
- **USD prices.** Stablecoins count as $1. WETH uses the Hyperliquid ETH mark (fresh within 15 minutes). Bin prices are trade execution prices, so the pool fee is included.
- **Market cap (M)** comes from GMGN's latest observation. Majors usually have none, so Buy Juice and Liquidity Deep Check are UNRESOLVED for them.
- **OI history** exists only from our own 5-minute polls, so the 24h OI direction stays UNRESOLVED until 24h of polls exist.
- **The pot job** blocks the 2-minute cycle for about 4 minutes once an hour (single process, shared budgets). No data is lost, because the cursors catch up on the next cycle.
- **Uniswap API quotes.** There's no Uniswap API key, so every action is `null` with the reason stated. Thin-pool sizes come from keyless on-chain quoter contracts instead.
- **Trust.** Trust is security + pool authority + pool stability, and pool size isn't part of it. Switching a token's authoritative pool (for example to a deeper v4 pool) makes it UNTRUSTED for 24h under the pool-stability rule.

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

