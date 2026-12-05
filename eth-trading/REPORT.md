# eth-trading — pot discovery + signals (Uniswap v2/v3/v4, PancakeSwap v3)

Generated 2026-12-05 13:52 UTC from `data/eth.db` (402.8 MB) and `out/`. Ethereum mainnet, read-only, no wallets. Verdicts refresh every 2 minutes in `out/verdicts.json`.

## Pot

- **Size: 147 active** (+0 held as untrusted for diagnosis). The target is 150, the soft minimum 100 and the hard maximum 200.
- **Sources.** GMGN `/v1/market/rank` run 20 at 2026-12-05 13:27 UTC made 12/12 ranking calls (5m/1h/6h/24h × volume/swaps/price change, top 100 each, filter `not_honeypot`), giving **295 unique tokens** with full provenance in `gmgn_obs`. GMGN only nominates tokens. Each pool is proven on-chain through the approved factories (Uniswap v2, Uniswap v3 at 100/500/3000/10000, PancakeSwap v3 at 100/500/2500/10000) against WETH, USDC, USDT and DAI, with `factory()` and `token0()` checked on the pool itself. Uniswap v4 pools come from the singleton PoolManager's `Initialize` events (native ETH also counts as a quote): the PoolId must hash from its own key (currency0, currency1, fee, tickSpacing, hooks) and the canonical StateView must return live state for it.
- **Authoritative pools by venue:** pcs_v3 1, v2 48, v3 57, v4 41.
- **Lanes:** normal 147. Fresh-pool factory events seen: 91 (scanned from PairCreated/PoolCreated). Only pools whose token is also in the current GMGN set, and that are its first credible liquid WETH/stable market, can enter the Fresh lane.
- **GoPlus security** (12h cache): PASS 166, FAIL 9, UNRESOLVED 10. An UNRESOLVED token keeps its normal verdict with security 'pending' and 'security check pending' in the reason; only a FAIL makes it UNTRUSTED. Missing honeypot / sell-tax fields come from honeypot.is.
- **Uniswap v4:** 157,167 indexed pools with an approved quote side (38,330 with a hook). In the pot, 41 tokens use a v4 authoritative pool, 3 of them with a custom hook. A hooked pool is chosen only when the token has no usable hook-free pool, and its verdict is UNTRUSTED ("custom hook"): hook code is unknown, so it fails closed.
- **Majors (benchmarks, outside the count):** ETH=WETH (v3 vs USDC), BTC=WBTC (v3 vs WETH), GOLD=PAXG (v2 vs WETH), GOLD=XAUt (v3 vs USDT). Pegged/wrapped copies grouped under their underlying this run: cbBTC→BTC, cirBTC→BTC, weETH→ETH, rETH→ETH, tBTC→BTC.

### Picker (run 20)

151 of 307 candidates pass and 156 fail. fresh fail 1, normal fail 155, normal pass 151.

| Fail reason | Tokens |
|---|---|
| txns24<100 | 138 |
| liq<5k | 20 |
| no approved authoritative pool | 11 |
| security FAIL | 5 |
| liq<3k | 1 |
| txns24<50 | 1 |

Gates (original Petty Larceny Picker): Normal requires authoritative liquidity ≥ $5k, ≥ 100 transactions in 24h, a usable price and a valid approved authoritative pool. Fresh requires pool age > 20 min, ≥ 50 transactions and liquidity ≥ $3k. No volume floor in either lane. GoPlus security and factory pool-authority checks apply to both. Liquidity is the authoritative pool's on-chain reserves. Transactions are 24h Swap events summed over the token's measured approved pools (Uniswap counted exactly up to 200 per pool via the subgraph, PancakeSwap via eth_getLogs).

Rotation events so far: displaced 1, entered 220, removed 72, untrusted 1. Rules: entrants must beat the weakest removable incumbent by ×1.25 + 0.25 in GMGN score, minimum residence is 2.5h, and removal is immediate for honeypot/sell failure, an invalid pool, an unusable price or a liquidity collapse (< 25% of entry). Normal removal happens after 3 runs absent from GMGN, 6h without meaningful swaps or 2 liquidity failures.

## Current verdicts (2026-12-05T13:51:15Z)

Labels: **NO_DATA** 81, **WAIT** 59, **UNTRUSTED** 5, **HOT** 4, **COOLED** 2.

| Token | Kind | Label | Reason | H (wake) | Cont. | Exh. | Ext. | Fade | Pace | BJ | LD | Perp 1h | Funding |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| QNT | pot | HOT | Continuation positive (0.38), no Exhaustion; Main pool moved to a deeper pool (v3 0x24ee…b9df -> v4 0xd574…991a, liquidity $420,701 -> $775,170) | 0.19 | 0.38 | 0.01 | 0.01 | — | 0.03 | — | 0.04 | NO_PERP | — |
| STRK | pot | HOT | Continuation positive (0.33), no Exhaustion; thin pool: pool is $53.4k; keep buys under ~$1.3k to stay under 2% impact | 0.46 | 0.33 | 0.03 | 0.01 | — | 0.03 | — | 0.03 | NEW_LONGS | NEUTRAL |
| QANX | pot | HOT | Wake promoted (H 0.05), no Exhaustion | 0.05 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.13 | NO_PERP | — |
| KURO | pot | HOT | Wake promoted (H 0.00), no Exhaustion; thin pool: pool is $22.2k; keep buys under ~$210 to stay under 2% impact | 0.00 | 0.00 | 0.03 | 0.00 | — | 0.01 | — | 0.22 | NO_PERP | — |
| WETH | major | COOLED | perp LONG_LIQUIDATION over 1h with price -1.2% | 0.08 | 0.00 | 0.00 | 0.01 | — | 0.00 | — | — | LONG_LIQUIDATION | NEUTRAL |
| Casper | pot | COOLED | Exhaustion positive (0.57 >= 0.40); thin pool: pool is $14.1k; keep buys under ~$130 to stay under 2% impact | 0.00 | — | 0.57 | 0.00 | — | 0.00 | — | 0.25 | NO_PERP | — |
| WBTC | major | WAIT | no Wake, no Continuation: nothing to act on | 0.10 | 0.00 | 0.00 | 0.01 | — | 0.00 | — | — | FLAT | NEUTRAL |
| PAXG | major | WAIT | no Wake, no Continuation: nothing to act on | 0.01 | 0.00 | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.17 | FLAT | NEUTRAL |
| XAUt | major | WAIT | no Wake, no Continuation: nothing to act on | 0.01 | 0.09 | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.10 | NO_PERP | — |
| UNI | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.14 | 0.00 | 0.00 | 0.01 | — | 0.00 | — | 0.11 | FLAT | NEUTRAL |
| AAVE | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.10 | 0.00 | 0.00 | 0.00 | — | 0.00 | 0.05 | 0.20 | FLAT | CROWDED_SHORT |
| PEPE | pot | WAIT | no Wake, no Continuation: nothing to act on; pool moved, old depth unknown (v3 0x1195…7b58 -> v2 0xa43f…ec9f, new pool liquidity $20,871,371) | 0.15 | 0.19 | 0.02 | 0.01 | — | 0.00 | — | 0.29 | FLAT | NEUTRAL |
| LINK | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.10 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.10 | FLAT | NEUTRAL |
| SKY | pot | WAIT | no Wake, no Continuation: nothing to act on; Main pool moved to a deeper pool (v3 0x7645…0628 -> v4 0x949c…43a3, liquidity $861,057 -> $1,076,926) | 0.04 | 0.13 | 0.01 | 0.00 | — | 0.00 | — | 0.17 | FLAT | NEUTRAL |
| ENA | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.16 | 0.00 | 0.00 | 0.00 | — | 0.11 | — | 0.04 | FLAT | CROWDED_SHORT |
| NEAR | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.18 | — | 0.00 | 0.01 | — | 0.00 | — | 0.29 | FLAT | CROWDED_SHORT |
| WPEARL | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.03 | 0.01 | — | 0.00 | — | 0.61 | NO_PERP | — |
| ONDO | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.13 | 0.08 | 0.05 | 0.01 | — | 0.00 | — | 0.07 | FLAT | NEUTRAL |
| SPX | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.13 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.31 | FLAT | NEUTRAL |
| BEAM | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.20 | 0.20 | 0.00 | 0.01 | — | 0.01 | — | 0.22 | NO_PERP | — |
| RLB | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.02 | — | 0.02 | 0.01 | — | 0.00 | — | 0.43 | NO_PERP | — |
| NPC | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.18 | 0.00 | 0.00 | 0.00 | — | 0.03 | — | 0.35 | NO_PERP | — |
| RAIL | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.07 | — | 0.00 | 0.00 | — | 0.00 | — | 0.55 | NO_PERP | — |
| SNOWMOON | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.13 | — | 0.20 | NO_PERP | — |
| ETHFI | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.14 | — | 0.00 | 0.00 | — | 0.00 | — | 0.08 | FLAT | NEUTRAL |
| wTAO | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.17 | 0.22 | 0.01 | 0.00 | — | 0.00 | — | 0.29 | NO_PERP | — |
| LIT | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.09 | — | 0.00 | 0.00 | — | 0.00 | — | 0.12 | FLAT | NEUTRAL |
| ZAMA | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.10 | 0.00 | 0.00 | 0.00 | — | 0.03 | — | 0.07 | NO_PERP | — |
| TRAC | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.10 | — | 0.02 | 0.01 | — | 0.00 | — | 0.11 | NO_PERP | — |
| SPCXon | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.01 | — | 0.00 | 0.00 | — | 0.00 | — | 0.49 | NO_PERP | — |
| MEME | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.02 | 0.00 | — | 0.00 | — | 0.13 | FLAT | CROWDED_SHORT |
| RNDR | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.17 | — | 0.00 | 0.01 | — | 0.00 | — | 0.10 | NO_PERP | — |
| FET | pot | WAIT | no Wake, no Continuation: nothing to act on; Main pool moved to a deeper pool (v3 0x7441…5377 -> v4 0x3d8a…9528, liquidity $65,985 -> $842,623) | 0.00 | — | 0.01 | 0.00 | — | 0.00 | 0.00 | 0.15 | FLAT | CROWDED_SHORT |
| SHFL | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.46 | NO_PERP | — |
| ICP | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.14 | — | 0.00 | 0.01 | — | 0.00 | — | 0.39 | NEW_LONGS | CROWDED_SHORT |
| DOGE | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.08 | 0.00 | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.66 | FLAT | NEUTRAL |
| PENDLE | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.10 | — | 0.00 | 0.00 | — | 0.00 | — | 0.05 | FLAT | NEUTRAL |
| OHM | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.03 | — | 0.00 | 0.00 | — | 0.00 | — | 0.31 | NO_PERP | — |
| FLOKI | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.10 | — | 0.00 | 0.00 | — | 0.00 | — | 0.36 | FLAT | NEUTRAL |
| Neiro | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.11 | — | 0.00 | 0.00 | — | 0.00 | 0.04 | 0.61 | SHORT_COVERING | NEUTRAL |
| TEL | pot | WAIT | no Wake, no Continuation: nothing to act on; thin pool: pool is $71.2k; keep buys under ~$1.9k to stay under 2% impact | 0.14 | — | 0.00 | 0.00 | — | 0.00 | — | 0.06 | NO_PERP | — |
| ASTEROID | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.08 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.78 | NO_PERP | — |
| SHIB | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.16 | — | 0.00 | 0.00 | — | 0.00 | — | 0.05 | FLAT | NEUTRAL |
| MORPHO | pot | WAIT | no Wake, no Continuation: nothing to act on; thin pool: pool is $63.4k; keep buys under ~$2k to stay under 2% impact | 0.17 | — | 0.00 | 0.00 | — | 0.00 | — | 0.04 | FLAT | CROWDED_SHORT |
| INJ | pot | WAIT | no Wake, no Continuation: nothing to act on; Main pool moved to a deeper pool (v3 0x6c06…3aa8 -> v4 0xbe0c…cbb3, liquidity $41,651 -> $290,977) | 0.00 | — | 0.00 | 0.00 | — | 0.00 | — | 0.15 | FLAT | CROWDED_SHORT |
| Yee | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.15 | — | 0.00 | 0.00 | — | 0.00 | — | 0.50 | NO_PERP | — |
| M87 | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.10 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.64 | NO_PERP | — |
| EUL | pot | WAIT | no Wake, no Continuation: nothing to act on; Main pool moved to a deeper pool (v3 0xb003…9fb4 -> v4 0x8397…6baa, liquidity $11,799 -> $369,706) | 0.00 | 0.00 | 0.01 | 0.01 | — | 0.00 | — | 0.16 | NO_PERP | — |
| AURORA | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.11 | — | — | — | — | 0.00 | 0.01 | 0.27 | NO_PERP | — |
| CTM | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.05 | 0.00 | 0.00 | 0.00 | — | 0.03 | — | 0.50 | NO_PERP | — |
| FOLD | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.06 | — | 0.00 | 0.00 | — | 0.00 | — | 0.40 | NO_PERP | — |
| WLD | pot | WAIT | no Wake, no Continuation: nothing to act on; thin pool: pool is $96.1k; keep buys under ~$2.4k to stay under 2% impact | 0.03 | — | 0.01 | 0.00 | — | 0.00 | — | 0.03 | FLAT | NEUTRAL |
| USUAL | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.15 | 0.00 | 0.00 | 0.01 | — | 0.01 | — | 0.21 | NEW_LONGS | NEUTRAL |
| DRV | pot | WAIT | no Wake, no Continuation: nothing to act on; security check pending | 0.00 | 0.00 | 0.00 | 0.00 | — | 0.01 | — | 0.17 | NO_PERP | — |
| ADS | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.11 | — | 0.00 | 0.00 | — | 0.00 | — | 0.42 | NO_PERP | — |
| NIL | pot | WAIT | no Wake, no Continuation: nothing to act on; security check pending | 0.01 | — | 0.00 | 0.00 | — | 0.00 | — | 0.30 | FLAT | NEUTRAL |
| ANON | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.00 | — | 0.00 | 0.00 | — | 0.00 | 0.00 | 0.34 | NO_PERP | — |
| IMD | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.04 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.40 | NO_PERP | — |
| CON | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.14 | 0.00 | 0.00 | 0.01 | — | 0.02 | — | 0.52 | NO_PERP | — |
| VSN | pot | WAIT | no Wake, no Continuation: nothing to act on; security check pending | 0.00 | — | 0.01 | 0.01 | — | 0.00 | — | 0.37 | NO_PERP | — |
| LQDM | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.05 | — | — | — | — | 0.00 | 0.00 | 0.38 | NO_PERP | — |
| SHX | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.04 | — | 0.00 | 0.00 | — | 0.00 | — | 0.46 | NO_PERP | — |
| APE | pot | WAIT | no Wake, no Continuation: nothing to act on; Main pool moved to a deeper pool (v3 0xac4b…7daf -> v4 0x9ecc…4441, liquidity $39,547 -> $42,057); thin pool: pool is $39.5k; keep buys under ~$900 to stay under 2% impact | 0.14 | — | — | — | — | 0.00 | 0.00 | 0.07 | FLAT | NEUTRAL |
| WOO | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.14 | — | 0.01 | 0.00 | — | 0.00 | — | 0.33 | NO_PERP | — |
| CAW | pot | WAIT | no Wake, no Continuation: nothing to act on | 0.05 | — | 0.00 | 0.00 | — | 0.00 | — | 0.63 | NO_PERP | — |
| HYPER | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $95.9k; keep buys under ~$930 to stay under 2% impact | 0.03 | — | — | — | — | 0.04 | — | 0.30 | FLAT | NEUTRAL |
| ADI | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); security check pending | 0.00 | — | — | — | — | 0.00 | — | 0.13 | NO_PERP | — |
| NAORIS | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.08 | NO_PERP | — |
| COMP | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); Main pool moved to a deeper pool (v3 0x4786…4c0f -> v3 0xea4b…2ab6, liquidity $454,787 -> $686,794) | 0.00 | — | — | — | — | 0.00 | — | 0.30 | LONG_LIQUIDATION | NEUTRAL |
| puppies | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.04 | — | — | — | — | 0.00 | — | 0.49 | NO_PERP | — |
| REKT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.08 | — | — | — | — | 0.00 | — | 0.45 | NO_PERP | — |
| Mog | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.09 | — | — | — | — | 0.00 | — | 0.60 | NO_PERP | — |
| SSV | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.22 | NO_PERP | — |
| SUPER | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.12 | — | — | — | — | 0.00 | — | 0.37 | FLAT | NEUTRAL |
| HEZ | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.03 | — | — | — | — | 0.00 | — | 0.57 | NO_PERP | — |
| CRV | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); Main pool moved to a deeper pool (v3 0x919f…af79 -> v4 0x540a…6557, liquidity $99,198 -> $179,965) | 0.09 | — | — | — | — | 0.00 | — | 0.15 | FLAT | CROWDED_SHORT |
| ZRO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $32k; keep buys under ~$580 to stay under 2% impact | 0.18 | — | — | — | — | 0.00 | — | 0.04 | FLAT | NEUTRAL |
| HEX | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.06 | — | — | — | — | 0.00 | — | 0.31 | NO_PERP | — |
| ELON | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.11 | — | — | — | — | 0.00 | — | 0.75 | NO_PERP | — |
| AMP | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $33.7k; keep buys under ~$310 to stay under 2% impact | 0.26 | — | — | — | — | 0.00 | — | 0.10 | NO_PERP | — |
| SUSHI | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $64.2k; keep buys under ~$620 to stay under 2% impact | 0.10 | — | — | — | — | 0.00 | — | 0.16 | FLAT | NEUTRAL |
| FORT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.17 | NO_PERP | — |
| AIOZ | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.10 | — | — | — | — | 0.00 | — | 0.47 | NO_PERP | — |
| XYO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); Main pool moved to a deeper pool (v3 0xe331…c2da -> v4 0x3485…9906, liquidity $18,686 -> $148,008) | 0.09 | — | — | — | — | 0.00 | — | 0.20 | NO_PERP | — |
| ANYONE | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.08 | — | — | — | — | 0.00 | — | 0.50 | NO_PERP | — |
| XCN | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.03 | — | — | — | — | 0.00 | — | 0.18 | NO_PERP | — |
| APU | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.09 | — | — | — | — | 0.00 | — | 0.72 | NO_PERP | — |
| GRT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $87.8k; keep buys under ~$870 to stay under 2% impact | 0.18 | — | — | — | — | 0.00 | — | 0.09 | NO_PERP | — |
| BANANA | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.14 | — | — | — | — | 0.00 | — | 0.50 | FLAT | NEUTRAL |
| KCS | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.08 | — | — | — | — | 0.00 | — | 0.26 | NO_PERP | — |
| STORJ | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $33.6k; keep buys under ~$310 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.19 | NO_PERP | — |
| POPO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $15.5k; keep buys under ~$150 to stay under 2% impact | 0.29 | — | — | — | — | 0.00 | — | 0.42 | NO_PERP | — |
| POWR | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.09 | — | — | — | — | 0.00 | — | 0.34 | NO_PERP | — |
| PQE | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $6.9k; keep buys under ~$67 to stay under 2% impact | 0.85 | — | — | — | — | 0.00 | — | 0.30 | NO_PERP | — |
| APEX | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.14 | FLAT | NEUTRAL |
| NEXO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.08 | — | — | — | — | 0.00 | — | 0.13 | NO_PERP | — |
| ATH | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.19 | — | — | — | — | 0.00 | — | 0.16 | NO_PERP | — |
| KISHU | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.09 | — | — | — | — | 0.00 | — | 0.72 | NO_PERP | — |
| BGB | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.07 | NO_PERP | — |
| TRX | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.34 | FLAT | NEUTRAL |
| MNT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $8.8k; keep buys under ~$170 to stay under 2% impact | 0.09 | — | — | — | — | 0.00 | — | 0.04 | FLAT | NEUTRAL |
| LEAN | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $8.2k; keep buys under ~$81 to stay under 2% impact | 0.09 | — | — | — | — | 0.00 | — | 0.95 | NO_PERP | — |
| NYM | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $82.2k; keep buys under ~$1.8k to stay under 2% impact | 0.13 | — | — | — | — | 0.00 | — | 0.29 | NO_PERP | — |
| NVDAon | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $95.5k; keep buys under ~$11k to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.25 | NO_PERP | — |
| H | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); security check pending | 0.00 | — | — | — | — | 0.00 | — | 0.21 | NO_PERP | — |
| INX | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.14 | — | — | — | — | 0.00 | — | 0.19 | NO_PERP | — |
| ARB | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $18.2k; keep buys under ~$360 to stay under 2% impact | 0.19 | — | — | — | — | 0.00 | — | 0.06 | FLAT | NEUTRAL |
| KITE | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.15 | NO_PERP | — |
| ZIK | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); Main pool moved to a deeper pool (v3 0x84fd…bd5a -> v4 0x5202…f2c6, liquidity $2,238,971 -> $4,743,469) | 0.08 | — | — | — | — | 0.00 | — | 0.31 | NO_PERP | — |
| FUN | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.24 | NO_PERP | — |
| STOCKER | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $15.4k; keep buys under ~$220 to stay under 2% impact | 0.09 | — | — | — | — | 0.00 | — | 0.52 | NO_PERP | — |
| W | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $57.7k; keep buys under ~$1.5k to stay under 2% impact | 0.18 | — | — | — | — | 0.00 | — | 0.18 | FLAT | NEUTRAL |
| WLFI | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.07 | — | — | — | — | 0.00 | — | 0.13 | FLAT | NEUTRAL |
| RAVE | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $61.3k; keep buys under ~$740 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.18 | NO_PERP | — |
| CFG | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.10 | — | — | — | — | 0.00 | — | 0.20 | NO_PERP | — |
| TRIA | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.35 | NO_PERP | — |
| SYRUP | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.10 | — | — | — | — | 0.00 | — | 0.22 | FLAT | NEUTRAL |
| FLUID | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.09 | — | — | — | — | 0.00 | — | 0.44 | NO_PERP | — |
| RARE | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $54.7k; keep buys under ~$540 to stay under 2% impact | 0.09 | — | — | — | — | 0.00 | — | 0.30 | NO_PERP | — |
| SPK | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.21 | NO_PERP | — |
| HUNT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.02 | — | — | — | — | 0.00 | — | 0.46 | NO_PERP | — |
| AEVO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.09 | — | — | — | — | 0.00 | — | 0.34 | NO_PERP | — |
| EDU | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $67.1k; keep buys under ~$650 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.73 | NO_PERP | — |
| ORBS | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.19 | NO_PERP | — |
| 01 | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.07 | — | — | — | — | 0.00 | — | 0.72 | NO_PERP | — |
| DEXE | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.19 | — | — | — | — | 0.00 | — | 0.14 | NO_PERP | — |
| CHIP | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $61.8k; keep buys under ~$590 to stay under 2% impact | 0.00 | — | — | — | — | 0.00 | — | 0.91 | FLAT | CROWDED_SHORT |
| MATIC | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.12 | — | — | — | — | 0.00 | — | 0.05 | NO_PERP | — |
| COW | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.05 | — | — | — | — | 0.00 | — | 0.18 | NO_PERP | — |
| API3 | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); Main pool moved to a deeper pool (v2 0x4dd2…e8c4 -> v4 0x81a9…b05f, liquidity $67,421 -> $522,253) | 0.09 | — | — | — | — | 0.00 | — | 0.41 | NO_PERP | — |
| wojak | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.06 | — | — | — | — | 0.00 | — | 0.46 | NO_PERP | — |
| OMIKAMI | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.71 | NO_PERP | — |
| GNO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); Main pool moved to a deeper pool (v3 0xf787…1744 -> v3 0xa464…7aee, liquidity $44,318 -> $56,384); thin pool: pool is $57.1k; keep buys under ~$1.6k to stay under 2% impact | 0.10 | — | — | — | — | 0.00 | — | 0.04 | NO_PERP | — |
| XPR | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $64.5k; keep buys under ~$2.1k to stay under 2% impact | 0.03 | — | — | — | — | 0.00 | — | 0.13 | NO_PERP | — |
| SATOSHI | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $5.8k; keep buys under ~$57 to stay under 2% impact | 0.09 | — | — | — | — | 0.00 | — | 0.99 | NO_PERP | — |
| 1INCH | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.10 | — | — | — | — | 0.00 | — | 0.26 | NO_PERP | — |
| TONCOIN | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.09 | — | — | — | — | 0.00 | — | 0.58 | NO_PERP | — |
| CRO | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.09 | — | — | — | — | 0.00 | — | 0.09 | NO_PERP | — |
| DEXT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.13 | — | — | — | — | 0.00 | — | 0.32 | NO_PERP | — |
| NEWT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); security check pending | 0.10 | — | — | — | — | 0.00 | — | 0.18 | NO_PERP | — |
| TOKEN | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.06 | — | — | — | — | 0.00 | — | 0.63 | NO_PERP | — |
| LQTY | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.08 | — | — | — | — | 0.00 | — | 0.40 | NO_PERP | — |
| PROMPT | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.00 | — | — | — | — | 0.00 | — | 0.28 | NO_PERP | — |
| zc | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...); thin pool: pool is $51.1k; keep buys under ~$510 to stay under 2% impact | 0.10 | — | — | — | — | 0.00 | — | 0.48 | NO_PERP | — |
| $PAAL | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.06 | — | — | — | — | 0.00 | — | 0.67 | NO_PERP | — |
| MOCA | pot | NO_DATA | 5 of 9 readings UNRESOLVED (continuation, short_term_fade, extension...) | 0.15 | — | — | — | — | 0.00 | — | 0.18 | NO_PERP | — |
| EIGEN | pot | UNTRUSTED | 60% of liquidity pulled in 24h; thin pool: pool is $78.5k; keep buys under ~$520 to stay under 2% impact | 0.09 | — | — | — | — | 0.00 | — | 0.15 | FLAT | NEUTRAL |
| TAC | pot | UNTRUSTED | 29% of liquidity pulled in 24h; thin pool: pool is $28.3k; keep buys under ~$730 to stay under 2% impact | 0.10 | 0.00 | 0.00 | 0.00 | — | 0.00 | — | 0.17 | NO_PERP | — |
| GWEI | pot | UNTRUSTED | custom hook 0xbb10beffcae36fbde7869ab3c3be37b24cc910c4 (unknown hook logic; pool authority not established) | 0.00 | — | — | — | — | 0.00 | — | 0.19 | NO_PERP | — |
| wOCT | pot | UNTRUSTED | custom hook 0x890681cff5ad2069f020027f41f5f68f6a292000 (unknown hook logic; pool authority not established) | 0.09 | — | — | — | — | 0.00 | — | 0.76 | NO_PERP | — |
| FWA | pot | UNTRUSTED | custom hook 0x2c67eba8a50af0db5fba55f725247a75cbda6444 (unknown hook logic; pool authority not established) | 0.09 | — | — | — | — | 0.00 | — | 0.76 | NO_PERP | — |

Trust is security (GoPlus) + pool authority (approved factory, or verified v4 PoolId without a custom hook) + pool stability (no > 25% net liquidity pull in 24h on the current pool; a main-pool change in the last 24h is UNTRUSTED only if the new pool is shallower or unverified, while a move to a deeper verified pool keeps the verdict with a "Main pool moved to a deeper pool" note). Pool size is not a trust criterion. Stablecoins (known list, or a 30-day price within $0.97–$1.03 with daily volatility ≤ 0.5%) are excluded from the pot.

### Thin pools (32)

Pools under $100k keep their normal verdict and get a warning with the largest buy that keeps estimated price impact under 2%. The size comes from on-chain quotes of the pool itself (V2 router, QuoterV2, PancakeSwap QuoterV2, V4Quoter) for a ladder from $5 to $20k, measured against a $1 quote so the pool fee cancels out. It's refreshed every 10 minutes.

| Token | Label | Venue | Pool liquidity | Max buy (< 2% impact) | Basis |
|---|---|---|---|---|---|
| SATOSHI | NO_DATA | v2 | $5,807 | $57 | UniswapV2Router02.getAmountsOut |
| PQE | NO_DATA | v2 | $6,891 | $67 | UniswapV2Router02.getAmountsOut |
| LEAN | NO_DATA | v2 | $8,184 | $81 | UniswapV2Router02.getAmountsOut |
| MNT | NO_DATA | v3 | $8,771 | $170 | Uniswap QuoterV2 |
| Casper | COOLED | v2 | $14,055 | $130 | UniswapV2Router02.getAmountsOut |
| STOCKER | NO_DATA | v3 | $15,439 | $220 | Uniswap QuoterV2 |
| POPO | NO_DATA | v2 | $15,467 | $150 | UniswapV2Router02.getAmountsOut |
| ARB | NO_DATA | v3 | $18,175 | $360 | Uniswap QuoterV2 |
| KURO | HOT | v2 | $22,247 | $210 | UniswapV2Router02.getAmountsOut |
| TAC | UNTRUSTED | v4 | $28,272 | $730 | Uniswap V4Quoter |
| ZRO | NO_DATA | v3 | $31,963 | $580 | Uniswap QuoterV2 |
| STORJ | NO_DATA | v2 | $33,606 | $310 | UniswapV2Router02.getAmountsOut |
| AMP | NO_DATA | v2 | $33,730 | $310 | UniswapV2Router02.getAmountsOut |
| APE | WAIT | v4 | $39,496 | $900 | Uniswap V4Quoter |
| zc | NO_DATA | v2 | $51,095 | $510 | UniswapV2Router02.getAmountsOut |
| STRK | HOT | v3 | $53,385 | $1,300 | Uniswap QuoterV2 |
| RARE | NO_DATA | v4 | $54,709 | $540 | Uniswap V4Quoter |
| GNO | NO_DATA | v3 | $57,100 | $1,600 | Uniswap QuoterV2 |
| W | NO_DATA | v4 | $57,709 | $1,500 | Uniswap V4Quoter |
| RAVE | NO_DATA | v4 | $61,293 | $740 | Uniswap V4Quoter |
| CHIP | NO_DATA | v3 | $61,776 | $590 | Uniswap QuoterV2 |
| MORPHO | WAIT | v3 | $63,402 | $2,000 | Uniswap QuoterV2 |
| SUSHI | NO_DATA | v2 | $64,223 | $620 | UniswapV2Router02.getAmountsOut |
| XPR | NO_DATA | v3 | $64,508 | $2,100 | Uniswap QuoterV2 |
| EDU | NO_DATA | v2 | $67,149 | $650 | UniswapV2Router02.getAmountsOut |
| TEL | WAIT | v3 | $71,208 | $1,900 | Uniswap QuoterV2 |
| EIGEN | UNTRUSTED | v3 | $78,471 | $520 | Uniswap QuoterV2 |
| NYM | NO_DATA | v3 | $82,175 | $1,800 | Uniswap QuoterV2 |
| GRT | NO_DATA | v2 | $87,795 | $870 | UniswapV2Router02.getAmountsOut |
| NVDAon | NO_DATA | v4 | $95,548 | $11,000 | Uniswap V4Quoter |
| HYPER | NO_DATA | v3 | $95,896 | $930 | Uniswap QuoterV2 |
| WLD | WAIT | v3 | $96,116 | $2,400 | Uniswap QuoterV2 |

Action: HOT and COOLING tokens would carry a read-only Uniswap API quote ($1,000 USDC → token). **There's no `UNISWAP_API_KEY` in the Keychain or in the HQ env files**, so every action is `null` with `action_status: "quote unavailable: no API key"`.

## Unresolved states

| Reading | Why | Tokens |
|---|---|---|
| buy_juice | fewer than two non-stale blocks | 85 |
| continuation | only 9/40 bins have trades (price) | 20 |
| short_term_fade | only 9/40 bins have trades (price) | 20 |
| extension | only 9/40 bins have trades (price) | 20 |
| exhaustion | only 9/40 bins have trades (price) | 20 |
| continuation | 3 priced bins in last 24m (need >= 4) | 12 |
| continuation | only 10/40 bins have trades (price) | 12 |
| short_term_fade | only 10/40 bins have trades (price) | 12 |
| extension | only 10/40 bins have trades (price) | 12 |
| exhaustion | only 10/40 bins have trades (price) | 12 |
| continuation | only 6/40 bins have trades (price) | 10 |
| short_term_fade | only 6/40 bins have trades (price) | 10 |
| extension | only 6/40 bins have trades (price) | 10 |
| exhaustion | only 6/40 bins have trades (price) | 10 |
| continuation | 2 priced bins in last 24m (need >= 4) | 9 |
| continuation | 1 priced bins in last 24m (need >= 4) | 9 |
| continuation | only 3/40 bins have trades (price) | 9 |
| short_term_fade | only 3/40 bins have trades (price) | 9 |
| extension | only 3/40 bins have trades (price) | 9 |
| exhaustion | only 3/40 bins have trades (price) | 9 |
| continuation | only 5/40 bins have trades (price) | 8 |
| short_term_fade | only 5/40 bins have trades (price) | 8 |
| extension | only 5/40 bins have trades (price) | 8 |
| exhaustion | only 5/40 bins have trades (price) | 8 |
| continuation | only 7/40 bins have trades (price) | 6 |

UNRESOLVED is never treated as positive or trusted. The 2-minute price observations (`price_obs`) started with this deployment, so Wake and Current Heat need 40 minutes of them before they can resolve. The 120m trade packet is backfilled 2h from on-chain logs when an epoch opens.

## Leaderboards

**Hot now (HOT, ranked by H):** STRK (0.46), QNT (0.19), QANX (0.05), KURO (0.00)

**Worth buying (HOT/COOLING, no derivatives caution, by Continuation):** QNT (0.38), STRK (0.33), QANX (0.00), KURO (0.00)

**Best this year**

| # | By 1-year return | 1y | By YTD | YTD |
|---|---|---|---|---|
| 1 | ASTEROID | +7905.0% | ASTEROID | +8208.6% |
| 2 | NEAR | +54.1% | ADI | +448.4% |
| 3 | QNT | +22.2% | NEAR | +71.1% |
| 4 | MORPHO | -1.0% | QNT | +59.1% |
| 5 | RLB | -6.0% | LEAN | +32.6% |
| 6 | SATOSHI | -8.5% | MORPHO | +11.2% |
| 7 | TRX | -9.7% | INJ | +10.4% |
| 8 | XAUt | -10.7% | SHFL | +7.7% |
| 9 | PAXG | -11.0% | BEAM | +6.2% |
| 10 | BEAM | -11.9% | M87 | -7.9% |
| 11 | INJ | -16.0% | TRX | -9.1% |
| 12 | SHFL | -18.6% | SATOSHI | -11.7% |
| 13 | SKY | -20.3% | XAUt | -13.3% |
| 14 | HEZ | -21.3% | PAXG | -13.5% |
| 15 | M87 | -24.8% | NPC | -13.8% |
| 16 | QANX | -28.7% | SPK | -14.4% |
| 17 | SPK | -30.9% | HEZ | -19.3% |
| 18 | UNI | -34.3% | RLB | -19.4% |
| 19 | NPC | -36.6% | RNDR | -22.9% |
| 20 | PEPE | -38.1% | QANX | -26.1% |
| 21 | RNDR | -38.1% | SKY | -28.0% |
| 22 | KISHU | -38.9% | PEPE | -33.0% |
| 23 | Yee | -39.5% | KISHU | -36.1% |
| 24 | OHM | -40.3% | UNI | -36.1% |
| 25 | GNO | -46.1% | wTAO | -37.1% |

## Track record

`verdict_history` has 3100 label changes, each with the price at the call and the full readings. The scorer fills the price 1h, 6h and 24h later from `price_obs`. Hits: a HOT or HOT_STRETCHED call is a hit if the price rose, a COOLING or COOLED call is a hit if it fell.

| Label | Calls | 1h scored / hit rate | 6h | 24h |
|---|---|---|---|---|
| HOT | 359 | 346 / +45.7% | 229 / +36.7% | 0 / — |
| HOT_STRETCHED | 11 | 11 / +54.5% | 1 / +100.0% | 0 / — |
| COOLING | 7 | 7 / +71.4% | 2 / +100.0% | 0 / — |
| COOLED | 132 | 108 / +75.0% | 74 / +44.6% | 0 / — |

This is a stub until calls age past 1h, 6h and 24h.

## Ingestion, gaps and errors

- 52,748 swaps and 1,274 LP events in total. 151 open epochs, and 55,113 price observations.
- Swap source mix (last 2h): rpc:publicnode 5,064, rpc:tenderly 4,959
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
- **Pools read.** The trade-based readings merge swaps from every active approved pool of the token with at least 5% of 24h volume. Hooked or unverified v4 pools are excluded. The main (deepest verified) pool alone drives liquidity, sizing, trust, the action and the price observations. Each verdict lists `main_pool` and `pools_read` with their 24h volume shares.
- **Trust.** Trust is security + pool authority + pool stability, and pool size isn't part of it. Only a security FAIL makes a verdict UNTRUSTED. Pending security keeps the verdict, with `security: "pending"` and the reason suffix "security check pending". A main-pool change within 24h is UNTRUSTED only if the new pool is shallower or unverified. A move to a deeper verified pool keeps the verdict with a note, and so does a move where only the old pool's depth is unknown.
- **Security fallback.** GoPlus omits honeypot and sell tax for most proxy contracts. honeypot.is fills them; a token it can't simulate stays pending and is retried every 50 minutes.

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

