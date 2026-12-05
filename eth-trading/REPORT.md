# eth-trading — pot discovery + signals (Uniswap v2/v3/v4, PancakeSwap v3)

Generated 2026-12-05 09:35 UTC from `data/eth.db` (315.0 MB) and `out/`. Ethereum mainnet, read-only, no wallets. Verdicts refresh every 2 minutes in `out/verdicts.json`.

## Pot

- **Size: 140 active** (+0 held as untrusted for diagnosis). The target is 150, the soft minimum 100 and the hard maximum 200.
- **Sources.** GMGN `/v1/market/rank` run 15 at 2026-12-05 09:24 UTC made 12/12 ranking calls (5m/1h/6h/24h × volume/swaps/price change, top 100 each, filter `not_honeypot`), giving **242 unique tokens** with full provenance in `gmgn_obs`. GMGN only nominates tokens. Each pool is proven on-chain through the approved factories (Uniswap v2, Uniswap v3 at 100/500/3000/10000, PancakeSwap v3 at 100/500/2500/10000) against WETH, USDC, USDT and DAI, with `factory()` and `token0()` checked on the pool itself. Uniswap v4 pools come from the singleton PoolManager's `Initialize` events (native ETH also counts as a quote): the PoolId must hash from its own key (currency0, currency1, fee, tickSpacing, hooks) and the canonical StateView must return live state for it.
- **Authoritative pools by venue:** pcs_v3 1, v2 43, v3 58, v4 38.
- **Lanes:** normal 140. Fresh-pool factory events seen: 38 (scanned from PairCreated/PoolCreated). Only pools whose token is also in the current GMGN set, and that are its first credible liquid WETH/stable market, can enter the Fresh lane.
- **GoPlus security** (12h cache): PASS 132, FAIL 7, UNRESOLVED 33. An UNRESOLVED token can sit in the pot, but its verdict is UNTRUSTED until GoPlus answers.
- **Uniswap v4:** 157,114 indexed pools with an approved quote side (38,327 with a hook). In the pot, 38 tokens use a v4 authoritative pool, 3 of them with a custom hook. A hooked pool is chosen only when the token has no usable hook-free pool, and its verdict is UNTRUSTED ("custom hook"): hook code is unknown, so it fails closed.
- **Majors (benchmarks, outside the count):** ETH=WETH (v3 vs USDC), BTC=WBTC (v3 vs WETH), GOLD=PAXG (v2 vs WETH), GOLD=XAUt (v3 vs USDT). Pegged/wrapped copies grouped under their underlying this run: cirBTC→BTC, tBTC→BTC, rETH→ETH, cbBTC→BTC, weETH→ETH.

### Picker (run 15)

141 of 243 candidates pass and 102 fail. normal fail 102, normal pass 141.

| Fail reason | Tokens |
|---|---|
| txns24<100 | 92 |
| liq<5k | 10 |
| no approved authoritative pool | 7 |
| security FAIL | 2 |

Gates (original Petty Larceny Picker): Normal requires authoritative liquidity ≥ $5k, ≥ 100 transactions in 24h, a usable price and a valid approved authoritative pool. Fresh requires pool age > 20 min, ≥ 50 transactions and liquidity ≥ $3k. No volume floor in either lane. GoPlus security and factory pool-authority checks apply to both. Liquidity is the authoritative pool's on-chain reserves. Transactions are 24h Swap events summed over the token's measured approved pools (Uniswap counted exactly up to 200 per pool via the subgraph, PancakeSwap via eth_getLogs).

Rotation events so far: entered 190, removed 50, untrusted 1. Rules: entrants must beat the weakest removable incumbent by ×1.25 + 0.25 in GMGN score, minimum residence is 2.5h, and removal is immediate for honeypot/sell failure, an invalid pool, an unusable price or a liquidity collapse (< 25% of entry). Normal removal happens after 3 runs absent from GMGN, 6h without meaningful swaps or 2 liquidity failures.

## Current verdicts (2026-12-05T09:35:10Z)

Labels: **NO_DATA** 56, **WAIT** 49, **UNTRUSTED** 32, **COOLED** 4, **HOT** 3.

| Token | Kind | Label | Reason | H (wake) | Cont. | Exh. | Ext. | Fade | Pace | BJ | LD | Perp 1h | Funding |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| MEME | pot | HOT | Wake promoted (H 0.00), no Exhaustion | 0.00 | 0.26 | 0.07 | 0.00 | — | 0.02 | — | 0.14 | FLAT | CROWDED_SHORT |
| KURO | pot | HOT | Wake promoted (H 0.00), no Exhaustion; thin pool: pool is $25.8k; keep buys under ~$240 to stay under 2% impact | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.03 | — | 0.28 | NO_PERP | — |
| PQE | pot | HOT | Wake promoted (H 0.00), no Exhaustion; thin pool: pool is $6.8k; keep buys under ~$67 to stay under 2% impact | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.45 | NO_PERP | — |
| WBTC | major | COOLED | perp LONG_LIQUIDATION over 1h with price -1.6% | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | — | LONG_LIQUIDATION | NEUTRAL |
| HYPER | pot | COOLED | perp NEW_SHORTS over 1h with price -1.3% | 0.02 | 0.23 | 0.01 | 0.01 | — | 0.00 | — | 0.25 | NEW_SHORTS | NEUTRAL |
| FLOKI | pot | COOLED | perp NEW_SHORTS over 1h with price -1.7% | 0.00 | — | — | — | — | 0.00 | 0.02 | 0.48 | NEW_SHORTS | NEUTRAL |
| Casper | pot | COOLED | Exhaustion positive (1.00 >= 0.40); thin pool: pool is $12.2k; keep buys under ~$120 to stay under 2% impact | — | 0.07 | 1.00 | 0.76 | — | 0.44 | 0.00 | 0.10 | NO_PERP | — |
| WETH | major | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.11 | — | — | FLAT | NEUTRAL |
| PAXG | major | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.20 | FLAT | NEUTRAL |
| XAUt | major | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.13 | NO_PERP | — |
| AAVE | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.19 | FLAT | CROWDED_SHORT |
| QNT | pot | WAIT | no Wake, no Continuation: nothing to act on; new pool epoch 0.9h ago: moved from v3 to a deeper verified hook-free v4 pool ($420,701 -> $775,170) | 0.00 | — | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.06 | NO_PERP | — |
| ENA | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.17 | FLAT | CROWDED_SHORT |
| STRK | pot | WAIT | no Wake, no Continuation: nothing to act on; thin pool: pool is $54.1k; keep buys under ~$1.1k to stay under 2% impact | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.13 | 0.00 | 0.03 | FLAT | NEUTRAL |
| ONDO | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.11 | FLAT | NEUTRAL |
| SPX | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.48 | FLAT | NEUTRAL |
| BEAM | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.06 | 0.28 | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.25 | NO_PERP | — |
| NPC | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.48 | NO_PERP | — |
| QANX | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.01 | 0.00 | — | 0.00 | — | 0.27 | NO_PERP | — |
| SNOWMOON | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.33 | NO_PERP | — |
| ETHFI | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.10 | FLAT | NEUTRAL |
| ZAMA | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.09 | NO_PERP | — |
| TRAC | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.15 | NO_PERP | — |
| ICP | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.33 | FLAT | NEUTRAL |
| puppies | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.69 | NO_PERP | — |
| DOGE | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.77 | FLAT | NEUTRAL |
| PENDLE | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.11 | FLAT | NEUTRAL |
| REKT | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | 0.04 | 0.38 | NO_PERP | — |
| OHM | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.27 | NO_PERP | — |
| Mog | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.65 | NO_PERP | — |
| SSV | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | — | — | — | 0.00 | 0.00 | 0.31 | NO_PERP | — |
| Neiro | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | 0.01 | 0.58 | FLAT | NEUTRAL |
| TEL | pot | WAIT | no Wake, no Continuation: nothing to act on; thin pool: pool is $74.3k; keep buys under ~$2k to stay under 2% impact | 0.00 | — | 0.02 | 0.01 | — | 0.00 | — | 0.11 | NO_PERP | — |
| CRV | pot | WAIT | no Wake, no Continuation: nothing to act on; new pool epoch 0.9h ago: moved from v3 to a deeper verified hook-free v4 pool ($99,198 -> $179,965) | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.12 | FLAT | CROWDED_SHORT |
| HEX | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.09 | 0.00 | 0.00 | 0.00 | — | 0.01 | — | 0.15 | NO_PERP | — |
| ELON | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.79 | NO_PERP | — |
| XCN | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.19 | NO_PERP | — |
| APU | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | — | — | — | 0.00 | 0.00 | 0.72 | NO_PERP | — |
| BANANA | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.60 | FLAT | NEUTRAL |
| PNDC | pot | WAIT | no Wake, no Continuation: nothing to act on; thin pool: pool is $26.9k; keep buys under ~$120 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | 0.01 | 0.21 | NO_PERP | — |
| EUL | pot | WAIT | no Wake, no Continuation: nothing to act on; new pool epoch 0.9h ago: moved from v3 to a deeper verified hook-free v4 pool ($11,799 -> $369,706) | 0.07 | 0.00 | 0.00 | 0.00 | — | 0.27 | 0.00 | 0.14 | NO_PERP | — |
| POWR | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.01 | — | 0.30 | NO_PERP | — |
| MANYU | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.55 | NO_PERP | — |
| APEX | pot | WAIT | no Wake, no Continuation: nothing to act on; new pool epoch 7.5h ago (same pool, re-entered the pot) | 0.00 | — | 0.02 | 0.00 | — | 0.00 | — | 0.13 | FLAT | NEUTRAL |
| ATH | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.01 | — | 0.00 | 0.00 | — | 0.00 | — | 0.16 | NO_PERP | — |
| XPR | pot | WAIT | no Wake, no Continuation: nothing to act on; new pool epoch 4.5h ago (same pool, re-entered the pot); thin pool: pool is $68.1k; keep buys under ~$2.6k to stay under 2% impact | 0.00 | — | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.27 | NO_PERP | — |
| AURORA | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.01 | 0.00 | — | 0.00 | — | 0.23 | NO_PERP | — |
| CTM | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.43 | NO_PERP | — |
| INX | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.01 | 0.00 | 0.17 | NO_PERP | — |
| KITE | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.15 | NO_PERP | — |
| FUN | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.12 | NO_PERP | — |
| RAVE | pot | WAIT | no Wake, no Continuation: nothing to act on; thin pool: pool is $63.2k; keep buys under ~$760 to stay under 2% impact | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.11 | NO_PERP | — |
| ADS | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.39 | NO_PERP | — |
| CFG | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.21 | NO_PERP | — |
| ANON | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.50 | NO_PERP | — |
| CON | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.50 | NO_PERP | — |
| UNI | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.16 | FLAT | NEUTRAL |
| LINK | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.15 | FLAT | NEUTRAL |
| SKY | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...); new pool epoch 0.2h ago: moved from v3 to a deeper verified hook-free v4 pool ($861,057 -> $1,076,926) | — | — | — | — | — | 0.00 | — | 0.18 | FLAT | NEUTRAL |
| RAIL | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.55 | NO_PERP | — |
| wTAO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.67 | NO_PERP | — |
| LIT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.12 | FLAT | NEUTRAL |
| FET | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 0.9h ago: moved from v3 to a deeper verified hook-free v4 pool ($65,985 -> $842,623) | 0.00 | — | — | — | — | 0.00 | — | 0.24 | FLAT | CROWDED_SHORT |
| SHFL | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.46 | NO_PERP | — |
| SUPER | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.36 | FLAT | CROWDED_SHORT |
| HEZ | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.63 | NO_PERP | — |
| ASTEROID | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.79 | NO_PERP | — |
| SHIB | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.09 | FLAT | CROWDED_SHORT |
| ZRO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $38.8k; keep buys under ~$600 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.08 | FLAT | CROWDED_SHORT |
| INJ | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 0.9h ago: moved from v3 to a deeper verified hook-free v4 pool ($41,651 -> $290,977) | 0.00 | — | — | — | — | 0.00 | — | 0.15 | FLAT | CROWDED_SHORT |
| TOKEN | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.70 | NO_PERP | — |
| Yee | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.66 | NO_PERP | — |
| M87 | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.65 | NO_PERP | — |
| ENS | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.21 | FLAT | NEUTRAL |
| AMP | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $35.3k; keep buys under ~$320 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.17 | NO_PERP | — |
| AIOZ | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.47 | NO_PERP | — |
| XYO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 0.9h ago: moved from v3 to a deeper verified hook-free v4 pool ($18,686 -> $148,008) | 0.00 | — | — | — | — | 0.00 | — | 0.20 | NO_PERP | — |
| Metis | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.01 | — | 0.36 | NO_PERP | — |
| ANYONE | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.51 | NO_PERP | — |
| zc | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $57.4k; keep buys under ~$560 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.51 | NO_PERP | — |
| GRT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $92.7k; keep buys under ~$930 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.15 | NO_PERP | — |
| KCS | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.26 | NO_PERP | — |
| STORJ | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $36.2k; keep buys under ~$330 to stay under 2% impact | 0.03 | — | — | — | — | 0.00 | — | 0.22 | NO_PERP | — |
| ANDY | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.72 | NO_PERP | — |
| POL | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $24.4k; keep buys under ~$1.1k to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.07 | FLAT | NEUTRAL |
| POPO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $16.8k; keep buys under ~$160 to stay under 2% impact | 0.27 | — | — | — | — | 0.00 | — | 0.40 | NO_PERP | — |
| NEXO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 7.5h ago (same pool, re-entered the pot) | 0.00 | — | — | — | — | 0.00 | — | 0.19 | NO_PERP | — |
| CAW | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 6.5h ago (same pool, re-entered the pot) | 0.00 | — | — | — | — | 0.00 | — | 0.71 | NO_PERP | — |
| KISHU | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.72 | NO_PERP | — |
| BGB | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 4.5h ago (same pool, re-entered the pot) | 0.00 | — | — | — | — | 0.00 | — | 0.05 | NO_PERP | — |
| MOCA | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 4.5h ago (same pool, re-entered the pot) | 0.00 | — | — | — | — | 0.00 | — | 0.28 | NO_PERP | — |
| PROMPT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 3.4h ago (same pool, re-entered the pot) | 0.00 | — | — | — | — | 0.00 | — | 0.35 | NO_PERP | — |
| TRX | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 3.4h ago (same pool, re-entered the pot) | 0.00 | — | — | — | — | 0.00 | — | 0.33 | FLAT | NEUTRAL |
| RIO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $52.2k; keep buys under ~$780 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.38 | NO_PERP | — |
| LEAN | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 2.4h ago (same pool, re-entered the pot); thin pool: pool is $8k; keep buys under ~$78 to stay under 2% impact | 0.63 | — | — | — | — | 0.00 | — | 0.36 | NO_PERP | — |
| DEXT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 2.4h ago (same pool, re-entered the pot) | 0.00 | — | — | — | — | 0.00 | — | 0.48 | NO_PERP | — |
| NYM | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 1.4h ago (same pool, re-entered the pot); thin pool: pool is $86.2k; keep buys under ~$2.6k to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.34 | NO_PERP | — |
| Cake | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 1.4h ago (same pool, re-entered the pot) | 0.00 | — | — | — | — | 0.00 | — | 0.41 | FLAT | NEUTRAL |
| RPL | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 1.4h ago (same pool, re-entered the pot) | 0.00 | — | — | — | — | 0.00 | — | 0.33 | NO_PERP | — |
| TAC | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $36.7k; keep buys under ~$1.1k to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.23 | NO_PERP | — |
| ZIK | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.31 | NO_PERP | — |
| ATOS | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $14.9k; keep buys under ~$1.3k to stay under 2% impact | 0.02 | — | — | — | — | 0.00 | — | 0.03 | NO_PERP | — |
| FOLD | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.34 | NO_PERP | — |
| WLD | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.07 | UNRESOLVED | CROWDED_SHORT |
| STOCKER | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $17.1k; keep buys under ~$160 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.52 | NO_PERP | — |
| TRIA | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 0.9h ago (same pool, re-entered the pot) | 0.00 | — | — | — | — | 0.00 | — | 0.35 | NO_PERP | — |
| IMD | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.69 | NO_PERP | — |
| SPK | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.17 | NO_PERP | — |
| HUNT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); new pool epoch 0.9h ago (same pool, re-entered the pot) | 0.00 | — | — | — | — | 0.00 | — | 0.43 | NO_PERP | — |
| LQDM | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...) | — | — | — | — | — | 0.00 | — | 0.40 | NO_PERP | — |
| AEVO | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...); new pool epoch 0.2h ago (same pool, re-entered the pot) | — | — | — | — | — | 0.00 | — | 0.41 | NO_PERP | — |
| EDU | pot | NO_DATA | 7 of 9 readings UNRESOLVED (wake, current_heat, continuation...); new pool epoch 0.2h ago (same pool, re-entered the pot); thin pool: pool is $69.8k; keep buys under ~$670 to stay under 2% impact | — | — | — | — | — | 0.00 | — | 0.78 | NO_PERP | — |
| PEPE | pot | UNTRUSTED | pool epoch changed 13.3h ago; depth of old vs new pool UNRESOLVED | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.35 | FLAT | NEUTRAL |
| NEAR | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.21 | FLAT | CROWDED_SHORT |
| WPEARL | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.77 | NO_PERP | — |
| RLB | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.45 | NO_PERP | — |
| ADI | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | 0.13 | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.09 | NO_PERP | — |
| SPCXon | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.06 | — | 0.46 | NO_PERP | — |
| RNDR | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.02 | — | 0.09 | NO_PERP | — |
| NAORIS | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | 0.01 | 0.00 | — | 0.00 | — | 0.14 | NO_PERP | — |
| COMP | pot | UNTRUSTED | pool epoch changed 6.5h ago after 69% of the previous pool's liquidity was pulled | 0.10 | 0.07 | 0.07 | 0.01 | — | 0.01 | 0.00 | 0.20 | SHORT_COVERING | NEUTRAL |
| MORPHO | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $67.7k; keep buys under ~$2.1k to stay under 2% impact | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.06 | FLAT | CROWDED_SHORT |
| SUSHI | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $69.1k; keep buys under ~$660 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.21 | FLAT | CROWDED_SHORT |
| FORT | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.19 | NO_PERP | — |
| APE | pot | UNTRUSTED | liquidity removal of UNRESOLVED size in last 24h; thin pool: pool is $39.5k; keep buys under ~$14 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.18 | FLAT | NEUTRAL |
| PLUME | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $32.9k; keep buys under ~$31 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.13 | NO_PERP | — |
| MNT | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $10.5k; keep buys under ~$210 to stay under 2% impact | 0.00 | — | 0.02 | 0.01 | — | 0.00 | — | 0.03 | FLAT | CROWDED_SHORT |
| EIGEN | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.20 | FLAT | NEUTRAL |
| NVDAon | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.30 | NO_PERP | — |
| H | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | 0.18 | 0.00 | 0.00 | — | 0.05 | — | 0.18 | NO_PERP | — |
| ARB | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $19.4k; keep buys under ~$400 to stay under 2% impact | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.06 | UNRESOLVED | NEUTRAL |
| USUAL | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.43 | UNRESOLVED | NEUTRAL |
| W | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $61.7k; keep buys under ~$1.6k to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.29 | UNRESOLVED | CROWDED_SHORT |
| WLFI | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.15 | UNRESOLVED | NEUTRAL |
| STRCx | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $57.8k; keep buys under ~$600 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.13 | NO_PERP | — |
| DRV | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.22 | NO_PERP | — |
| NIL | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.30 | UNRESOLVED | NEUTRAL |
| SYRUP | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.23 | UNRESOLVED | NEUTRAL |
| FLUID | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.44 | NO_PERP | — |
| GWEI | pot | UNTRUSTED | custom hook 0xbb10beffcae36fbde7869ab3c3be37b24cc910c4 (unknown hook logic; pool authority not established) | 0.00 | — | — | — | — | 0.00 | — | 0.28 | NO_PERP | — |
| RARE | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported); thin pool: pool is $58.4k; keep buys under ~$570 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.26 | NO_PERP | — |
| VSN | pot | UNTRUSTED | security UNRESOLVED (honeypot / sell tax not reported) | 0.00 | — | — | — | — | 0.00 | — | 0.40 | NO_PERP | — |
| wOCT | pot | UNTRUSTED | custom hook 0x890681cff5ad2069f020027f41f5f68f6a292000 (unknown hook logic; pool authority not established) | — | — | — | — | — | 0.00 | — | 0.73 | NO_PERP | — |
| FWA | pot | UNTRUSTED | custom hook 0x2c67eba8a50af0db5fba55f725247a75cbda6444 (unknown hook logic; pool authority not established) | — | — | — | — | — | 0.00 | — | 0.77 | NO_PERP | — |

Trust is security (GoPlus) + pool authority (approved factory, or verified v4 PoolId without a custom hook) + pool stability (no > 25% net liquidity pull in 24h; a pool change in the last 24h is fine only if it moved to a deeper, verified, hook-free pool, and it is then noted as "new pool epoch" in the reason). Pool size is not a trust criterion. Stablecoins (known list or "USD" symbol priced within 2% of $1) are excluded from the pot.

### Thin pools (31)

Pools under $100k keep their normal verdict and get a warning with the largest buy that keeps estimated price impact under 2%. The size comes from on-chain quotes of the pool itself (V2 router, QuoterV2, PancakeSwap QuoterV2, V4Quoter) for a ladder from $5 to $20k, measured against a $1 quote so the pool fee cancels out. It's refreshed every 10 minutes.

| Token | Label | Venue | Pool liquidity | Max buy (< 2% impact) | Basis |
|---|---|---|---|---|---|
| PQE | HOT | v2 | $6,837 | $67 | UniswapV2Router02.getAmountsOut |
| LEAN | NO_DATA | v2 | $7,992 | $78 | UniswapV2Router02.getAmountsOut |
| MNT | UNTRUSTED | v3 | $10,547 | $210 | Uniswap QuoterV2 |
| Casper | COOLED | v2 | $12,228 | $120 | UniswapV2Router02.getAmountsOut |
| ATOS | NO_DATA | v4 | $14,939 | $1,300 | Uniswap V4Quoter |
| POPO | NO_DATA | v2 | $16,791 | $160 | UniswapV2Router02.getAmountsOut |
| STOCKER | NO_DATA | v3 | $17,076 | $160 | Uniswap QuoterV2 |
| ARB | UNTRUSTED | v3 | $19,368 | $400 | Uniswap QuoterV2 |
| POL | NO_DATA | v3 | $24,395 | $1,100 | Uniswap QuoterV2 |
| KURO | HOT | v2 | $25,757 | $240 | UniswapV2Router02.getAmountsOut |
| PNDC | WAIT | v3 | $26,855 | $120 | Uniswap QuoterV2 |
| PLUME | UNTRUSTED | v4 | $32,852 | $31 | Uniswap V4Quoter |
| AMP | NO_DATA | v2 | $35,336 | $320 | UniswapV2Router02.getAmountsOut |
| STORJ | NO_DATA | v2 | $36,160 | $330 | UniswapV2Router02.getAmountsOut |
| TAC | NO_DATA | v4 | $36,708 | $1,100 | Uniswap V4Quoter |
| ZRO | NO_DATA | v3 | $38,761 | $600 | Uniswap QuoterV2 |
| APE | UNTRUSTED | v3 | $39,550 | $14 | Uniswap QuoterV2 |
| RIO | NO_DATA | v3 | $52,230 | $780 | Uniswap QuoterV2 |
| STRK | WAIT | v3 | $54,098 | $1,100 | Uniswap QuoterV2 |
| zc | NO_DATA | v2 | $57,429 | $560 | UniswapV2Router02.getAmountsOut |
| STRCx | UNTRUSTED | v4 | $57,823 | $600 | Uniswap V4Quoter |
| RARE | UNTRUSTED | v4 | $58,353 | $570 | Uniswap V4Quoter |
| W | UNTRUSTED | v4 | $61,700 | $1,600 | Uniswap V4Quoter |
| RAVE | WAIT | v4 | $63,178 | $760 | Uniswap V4Quoter |
| MORPHO | UNTRUSTED | v3 | $67,695 | $2,100 | Uniswap QuoterV2 |
| XPR | WAIT | v3 | $68,053 | $2,600 | Uniswap QuoterV2 |
| SUSHI | UNTRUSTED | v2 | $69,131 | $660 | UniswapV2Router02.getAmountsOut |
| EDU | NO_DATA | v2 | $69,775 | $670 | UniswapV2Router02.getAmountsOut |
| TEL | WAIT | v3 | $74,269 | $2,000 | Uniswap QuoterV2 |
| NYM | NO_DATA | v3 | $86,229 | $2,600 | Uniswap QuoterV2 |
| GRT | NO_DATA | v2 | $92,700 | $930 | UniswapV2Router02.getAmountsOut |

Action: HOT and COOLING tokens would carry a read-only Uniswap API quote ($1,000 USDC → token). **There's no `UNISWAP_API_KEY` in the Keychain or in the HQ env files**, so every action is `null` with `action_status: "quote unavailable: no API key"`.

## Unresolved states

| Reading | Why | Tokens |
|---|---|---|
| buy_juice | fewer than two non-stale blocks | 58 |
| continuation | 3 priced bins in last 24m (need >= 4) | 14 |
| continuation | only 9/40 bins have trades (price) | 11 |
| short_term_fade | only 9/40 bins have trades (price) | 11 |
| extension | only 9/40 bins have trades (price) | 11 |
| exhaustion | only 9/40 bins have trades (price) | 11 |
| continuation | only 6/40 bins have trades (price) | 9 |
| short_term_fade | only 6/40 bins have trades (price) | 9 |
| extension | only 6/40 bins have trades (price) | 9 |
| exhaustion | only 6/40 bins have trades (price) | 9 |
| continuation | 2 priced bins in last 24m (need >= 4) | 8 |
| continuation | only 3/40 bins have trades (price) | 8 |
| short_term_fade | only 3/40 bins have trades (price) | 8 |
| extension | only 3/40 bins have trades (price) | 8 |
| exhaustion | only 3/40 bins have trades (price) | 8 |
| continuation | only 5/40 bins have trades (price) | 8 |
| short_term_fade | only 5/40 bins have trades (price) | 8 |
| extension | only 5/40 bins have trades (price) | 8 |
| exhaustion | only 5/40 bins have trades (price) | 8 |
| continuation | only 7/40 bins have trades (price) | 8 |
| short_term_fade | only 7/40 bins have trades (price) | 8 |
| extension | only 7/40 bins have trades (price) | 8 |
| exhaustion | only 7/40 bins have trades (price) | 8 |
| continuation | 1 priced bins in last 24m (need >= 4) | 7 |
| wake | 2 observations in 40m (need >= 5) | 7 |

UNRESOLVED is never treated as positive or trusted. The 2-minute price observations (`price_obs`) started with this deployment, so Wake and Current Heat need 40 minutes of them before they can resolve. The 120m trade packet is backfilled 2h from on-chain logs when an epoch opens.

## Leaderboards

**Hot now (HOT, ranked by H):** MEME (0.00), KURO (0.00), PQE (0.00)

**Worth buying (HOT/COOLING, no derivatives caution, by Continuation):** MEME (0.26), KURO (0.00), PQE (—)

**Best this year**

| # | By 1-year return | 1y | By YTD | YTD |
|---|---|---|---|---|
| 1 | ASTEROID | +8408.4% | ASTEROID | +8731.1% |
| 2 | NEAR | +67.8% | ADI | +444.9% |
| 3 | QNT | +28.8% | NEAR | +86.3% |
| 4 | MORPHO | +5.6% | QNT | +67.6% |
| 5 | RLB | -4.2% | MORPHO | +18.6% |
| 6 | BEAM | -6.6% | INJ | +18.4% |
| 7 | TRX | -9.3% | BEAM | +12.6% |
| 8 | INJ | -9.9% | SHFL | +8.2% |
| 9 | XAUt | -10.6% | M87 | -4.6% |
| 10 | PAXG | -10.7% | NPC | -7.0% |
| 11 | SHFL | -18.3% | TRX | -8.7% |
| 12 | SKY | -18.8% | XAUt | -13.3% |
| 13 | HEZ | -20.3% | PAXG | -13.3% |
| 14 | M87 | -22.1% | RNDR | -16.7% |
| 15 | UNI | -30.7% | RLB | -17.8% |
| 16 | NPC | -31.6% | HEZ | -18.2% |
| 17 | RNDR | -33.1% | ANDY | -25.8% |
| 18 | Yee | -34.1% | SKY | -26.7% |
| 19 | QANX | -34.4% | PEPE | -30.9% |
| 20 | PEPE | -36.2% | LEAN | -31.7% |
| 21 | KISHU | -37.8% | QANX | -32.0% |
| 22 | OHM | -38.1% | UNI | -32.6% |
| 23 | PNDC | -44.5% | wTAO | -33.6% |
| 24 | LINK | -44.6% | AIOZ | -34.0% |
| 25 | SSV | -46.7% | KISHU | -34.9% |

## Track record

`verdict_history` has 1988 label changes, each with the price at the call and the full readings. The scorer fills the price 1h, 6h and 24h later from `price_obs`. Hits: a HOT or HOT_STRETCHED call is a hit if the price rose, a COOLING or COOLED call is a hit if it fell.

| Label | Calls | 1h scored / hit rate | 6h | 24h |
|---|---|---|---|---|
| HOT | 288 | 258 / +50.4% | 103 / +49.5% | 0 / — |
| HOT_STRETCHED | 1 | 1 / +100.0% | 1 / +100.0% | 0 / — |
| COOLING | 3 | 3 / +100.0% | 1 / +100.0% | 0 / — |
| COOLED | 82 | 74 / +71.6% | 68 / +39.7% | 0 / — |

This is a stub until calls age past 1h, 6h and 24h.

## Ingestion, gaps and errors

- 35,554 swaps and 948 LP events in total. 144 open epochs, and 39,929 price observations.
- Swap source mix (last 2h): rpc:publicnode 3,769, rpc:tenderly 1,429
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
- **Trust.** Trust is security + pool authority + pool stability, and pool size isn't part of it. A pool change within 24h is UNTRUSTED unless it moved to a deeper, verified, hook-free pool and the old pool wasn't drained. That case is only noted ("new pool epoch") in the reason.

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

