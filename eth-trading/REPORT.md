# eth-trading — pot discovery + signals (Uniswap v2/v3/v4, PancakeSwap v3)

Generated 2026-12-05 17:16 UTC from `data/eth.db` (480.6 MB) and `out/`. Ethereum mainnet, read-only, no wallets. Verdicts refresh every 2 minutes in `out/verdicts.json`.

## Pot

- **Size: 150 active** (+0 held as untrusted for diagnosis). The target is 150, the soft minimum 100 and the hard maximum 200.
- **Sources.** GMGN `/v1/market/rank` run 23 at 2026-12-05 16:27 UTC made 12/12 ranking calls (5m/1h/6h/24h × volume/swaps/price change, top 100 each, filter `not_honeypot`), giving **294 unique tokens** with full provenance in `gmgn_obs`. GMGN only nominates tokens. Each pool is proven on-chain through the approved factories (Uniswap v2, Uniswap v3 at 100/500/3000/10000, PancakeSwap v3 at 100/500/2500/10000) against WETH, USDC, USDT and DAI, with `factory()` and `token0()` checked on the pool itself. Uniswap v4 pools come from the singleton PoolManager's `Initialize` events (native ETH also counts as a quote): the PoolId must hash from its own key (currency0, currency1, fee, tickSpacing, hooks) and the canonical StateView must return live state for it.
- **Authoritative pools by venue:** pcs_v3 1, v2 45, v3 63, v4 41.
- **Lanes:** normal 150. Fresh-pool factory events seen: 130 (scanned from PairCreated/PoolCreated). Only pools whose token is also in the current GMGN set, and that are its first credible liquid WETH/stable market, can enter the Fresh lane.
- **GoPlus security** (12h cache): PASS 169, FAIL 9, UNRESOLVED 11. An UNRESOLVED token keeps its normal verdict with security 'pending' and 'security check pending' in the reason; only a FAIL makes it UNTRUSTED. Missing honeypot / sell-tax fields come from honeypot.is.
- **Uniswap v4:** 157,202 indexed pools with an approved quote side (38,338 with a hook). In the pot, 41 tokens use a v4 authoritative pool, 3 of them with a custom hook. A hooked pool is chosen only when the token has no usable hook-free pool, and its verdict is UNTRUSTED ("custom hook"): hook code is unknown, so it fails closed.
- **Majors (benchmarks, outside the count):** ETH=WETH (v3 vs USDC), BTC=WBTC (v3 vs WETH), GOLD=PAXG (v2 vs WETH), GOLD=XAUt (v3 vs USDT). Pegged/wrapped copies grouped under their underlying this run: weETH→ETH, rETH→ETH, cirBTC→BTC, cbBTC→BTC, tBTC→BTC.

### Picker (run 23)

150 of 300 candidates pass and 150 fail. fresh fail 1, normal fail 149, normal pass 150.

| Fail reason | Tokens |
|---|---|
| too few transactions in 24h | 136 |
| liquidity too low | 17 |
| no approved authoritative pool | 7 |
| security FAIL | 6 |

Gates (original Petty Larceny Picker): the Normal lane needs enough liquidity in the authoritative pool, enough transactions in 24h, a usable price and a valid approved authoritative pool. The Fresh lane needs a pool that isn't brand new, with enough transactions and liquidity. Neither lane has a volume floor. GoPlus security and pool-authority checks apply to both. Transactions are 24h Swap events summed over the token's measured approved pools.

Rotation events so far: displaced 2, entered 244, removed 92, untrusted 1. Rules: an entrant must clearly beat the weakest removable incumbent's GMGN score, and every token stays a minimum time. Removal is immediate for a security failure, an invalid pool, an unusable price or a liquidity collapse. Otherwise a token leaves after being absent from GMGN for several runs, going quiet for hours, or repeatedly failing liquidity.

## Current verdicts (2026-12-05T17:14:17Z)

Labels: **WAIT** 83, **NO_DATA** 61, **HOT** 5, **UNTRUSTED** 4, **COOLED** 1.

| Token | Kind | Label | Reason | Perp 1h | Funding |
|---|---|---|---|---|---|
| WBTC | major | HOT | continuation is strong, with no sign of exhaustion | NEW_LONGS | NEUTRAL |
| STRK | pot | HOT | the token woke up, with no sign of exhaustion; thin pool: keep buys under ~$1.4k; larger buys move the price | SHORT_COVERING | NEUTRAL |
| SNOWMOON | pot | HOT | the token woke up, with no sign of exhaustion | NO_PERP | — |
| LIT | pot | HOT | continuation is strong, with no sign of exhaustion | FLAT | NEUTRAL |
| PQE | pot | HOT | the token woke up, with no sign of exhaustion; thin pool: keep buys under ~$59; larger buys move the price | NO_PERP | — |
| COMP | pot | COOLED | perp market shows longs being liquidated while price falls; Main pool moved to a deeper pool (v3 0x4786…4c0f -> v3 0xea4b…2ab6, liquidity $454,787 -> $686,794) | LONG_LIQUIDATION | NEUTRAL |
| WETH | major | WAIT | no wake-up and no continuation: nothing to act on | NEW_LONGS | NEUTRAL |
| PAXG | major | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| XAUt | major | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| UNI | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| AAVE | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| PEPE | pot | WAIT | no wake-up and no continuation: nothing to act on; pool moved, old depth unknown (v3 0x1195…7b58 -> v2 0xa43f…ec9f, new pool liquidity $20,871,371) | FLAT | CROWDED_SHORT |
| LINK | pot | WAIT | no wake-up and no continuation: nothing to act on | SHORT_COVERING | NEUTRAL |
| QNT | pot | WAIT | no wake-up and no continuation: nothing to act on; Main pool moved to a deeper pool (v3 0x24ee…b9df -> v4 0xd574…991a, liquidity $420,701 -> $775,170) | NO_PERP | — |
| SKY | pot | WAIT | no wake-up and no continuation: nothing to act on; Main pool moved to a deeper pool (v3 0x7645…0628 -> v4 0x949c…43a3, liquidity $861,057 -> $1,076,926) | FLAT | NEUTRAL |
| ENA | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| NEAR | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| WPEARL | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| ONDO | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| SPX | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | CROWDED_SHORT |
| BEAM | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| RLB | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| NPC | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| QANX | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| RAIL | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| ETHFI | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| HYPER | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| wTAO | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| ZAMA | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| TRAC | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| SPCXon | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| MEME | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| RNDR | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| FET | pot | WAIT | no wake-up and no continuation: nothing to act on; Main pool moved to a deeper pool (v3 0x7441…5377 -> v4 0x3d8a…9528, liquidity $65,985 -> $842,623) | FLAT | CROWDED_SHORT |
| SHFL | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| ICP | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | CROWDED_SHORT |
| NAORIS | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$230; larger buys move the price | NO_PERP | — |
| puppies | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| DOGE | pot | WAIT | no wake-up and no continuation: nothing to act on | SHORT_COVERING | NEUTRAL |
| PENDLE | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| REKT | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| OHM | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| Mog | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| SUPER | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | CROWDED_SHORT |
| Neiro | pot | WAIT | no wake-up and no continuation: nothing to act on | NEW_LONGS | NEUTRAL |
| TEL | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$2k; larger buys move the price | NO_PERP | — |
| CRV | pot | WAIT | no wake-up and no continuation: nothing to act on; Main pool moved to a deeper pool (v3 0x919f…af79 -> v4 0x540a…6557, liquidity $99,198 -> $179,965) | FLAT | CROWDED_SHORT |
| ASTEROID | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| KURO | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$220; larger buys move the price | NO_PERP | — |
| SHIB | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| ZRO | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$570; larger buys move the price | FLAT | NEUTRAL |
| MORPHO | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$2k; larger buys move the price | FLAT | NEUTRAL |
| HEX | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| ELON | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| SUSHI | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$630; larger buys move the price | FLAT | NEUTRAL |
| FORT | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| XYO | pot | WAIT | no wake-up and no continuation: nothing to act on; Main pool moved to a deeper pool (v3 0xe331…c2da -> v4 0x3485…9906, liquidity $18,686 -> $148,008) | NO_PERP | — |
| XCN | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| GRT | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$890; larger buys move the price | NO_PERP | — |
| BANANA | pot | WAIT | no wake-up and no continuation: nothing to act on | NEW_LONGS | NEUTRAL |
| APEX | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| NEXO | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| MNT | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$170; larger buys move the price | FLAT | NEUTRAL |
| CTM | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| H | pot | WAIT | no wake-up and no continuation: nothing to act on; security check pending | NO_PERP | — |
| INX | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| ARB | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$380; larger buys move the price | FLAT | NEUTRAL |
| FOLD | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| FUN | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| WLD | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$2.5k; larger buys move the price | FLAT | NEUTRAL |
| USUAL | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| WLFI | pot | WAIT | no wake-up and no continuation: nothing to act on | NEW_LONGS | NEUTRAL |
| DRV | pot | WAIT | no wake-up and no continuation: nothing to act on; security check pending | NO_PERP | — |
| ADS | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| ANON | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| CON | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| Casper | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$83; larger buys move the price | NO_PERP | — |
| SHX | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| MATIC | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| APE | pot | WAIT | no wake-up and no continuation: nothing to act on; Main pool moved to a deeper pool (v3 0xac4b…7daf -> v4 0x9ecc…4441, liquidity $39,547 -> $42,057); thin pool: keep buys under ~$900; larger buys move the price | FLAT | NEUTRAL |
| wojak | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| XPR | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$3.1k; larger buys move the price | NO_PERP | — |
| NEWT | pot | WAIT | no wake-up and no continuation: nothing to act on; security check pending | NO_PERP | — |
| LQTY | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| CAW | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| POL | pot | WAIT | no wake-up and no continuation: nothing to act on; thin pool: keep buys under ~$960; larger buys move the price | FLAT | NEUTRAL |
| MASK | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| INJ | pot | WAIT | no wake-up and no continuation: nothing to act on | FLAT | NEUTRAL |
| POWR | pot | WAIT | no wake-up and no continuation: nothing to act on | NO_PERP | — |
| ADI | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); security check pending | NO_PERP | — |
| FLOKI | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | FLAT | NEUTRAL |
| SSV | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| HEZ | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| Yee | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| M87 | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| AMP | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$310; larger buys move the price | NO_PERP | — |
| AIOZ | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| ANYONE | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| KCS | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| EUL | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); Main pool moved to a deeper pool (v3 0xb003…9fb4 -> v4 0x8397…6baa, liquidity $11,799 -> $369,706) | NO_PERP | — |
| ATH | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| AURORA | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| NYM | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$2.2k; larger buys move the price | NO_PERP | — |
| NVDAon | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$20k; larger buys move the price | NO_PERP | — |
| KITE | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| ZIK | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); Main pool moved to a deeper pool (v3 0x84fd…bd5a -> v4 0x5202…f2c6, liquidity $2,238,971 -> $4,743,469) | NO_PERP | — |
| STOCKER | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$150; larger buys move the price | NO_PERP | — |
| W | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$1.6k; larger buys move the price | FLAT | NEUTRAL |
| CFG | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| NIL | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); security check pending | FLAT | NEUTRAL |
| SYRUP | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | FLAT | NEUTRAL |
| FLUID | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| IMD | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| VSN | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); security check pending | NO_PERP | — |
| SPK | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| HUNT | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| LQDM | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| ORBS | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| 01 | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| DEXE | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| COW | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| GNO | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); Main pool moved to a deeper pool (v3 0xf787…1744 -> v3 0xa464…7aee, liquidity $44,318 -> $56,384); thin pool: keep buys under ~$1.6k; larger buys move the price | NO_PERP | — |
| SATOSHI | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$58; larger buys move the price | NO_PERP | — |
| 1INCH | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| TONCOIN | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| CRO | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| DEXT | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| TOKEN | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| PROMPT | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| zc | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$550; larger buys move the price | NO_PERP | — |
| $PAAL | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| ANDY | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| AXGT | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$93; larger buys move the price | NO_PERP | — |
| COTI | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$880; larger buys move the price | NO_PERP | — |
| Metis | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| VOW | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); Main pool moved to a deeper pool (v2 0x1e49…7db2 -> v4 0xa77b…b80c, liquidity $33,642 -> $76,156); thin pool: keep buys under ~$1.1k; larger buys move the price | NO_PERP | — |
| MANYU | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| OMI | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$250; larger buys move the price | NO_PERP | — |
| RPL | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| PLUME | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$30; larger buys move the price | NO_PERP | — |
| GALA | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$1k; larger buys move the price | NEW_LONGS | CROWDED_SHORT |
| JASMY | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$2k; larger buys move the price | NO_PERP | — |
| RIO | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$740; larger buys move the price | NO_PERP | — |
| API3 | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| PNDC | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$110; larger buys move the price | NO_PERP | — |
| STORJ | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$320; larger buys move the price | NO_PERP | — |
| CHIP | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$590; larger buys move the price | UNRESOLVED | NEUTRAL |
| OMIKAMI | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| EDU | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable); thin pool: keep buys under ~$650; larger buys move the price | NO_PERP | — |
| KISHU | pot | NO_DATA | not enough trading data to read this token (continuation, fade, stretch unreadable) | NO_PERP | — |
| TAC | pot | UNTRUSTED | 34% of liquidity pulled in 24h; thin pool: keep buys under ~$790; larger buys move the price | NO_PERP | — |
| GWEI | pot | UNTRUSTED | custom hook 0xbb10beffcae36fbde7869ab3c3be37b24cc910c4 (unknown hook logic; pool authority not established) | NO_PERP | — |
| wOCT | pot | UNTRUSTED | custom hook 0x890681cff5ad2069f020027f41f5f68f6a292000 (unknown hook logic; pool authority not established) | NO_PERP | — |
| MEME | pot | UNTRUSTED | custom hook 0x15e5e7206c661a1e881f5cd33a94eaf2328fa8cc (unknown hook logic; pool authority not established); security check pending; thin pool: keep buys under ~$240; larger buys move the price | NO_PERP | — |

Trust is security (GoPlus) + pool authority (approved factory, or verified v4 PoolId without a custom hook) + pool stability (no large net liquidity pull in 24h on the current pool; a main-pool change in the last 24h is UNTRUSTED only if the new pool is shallower or unverified, while a move to a deeper verified pool keeps the verdict with a "Main pool moved to a deeper pool" note). Pool size is not a trust criterion. Stablecoins (known list, or a price that has held its peg for a month) are excluded from the pot.

### Thin pools (37)

Thin pools keep their normal verdict and get a warning with the largest buy that doesn't move the price much. The size comes from on-chain quotes of the pool itself (V2 router, QuoterV2, PancakeSwap QuoterV2, V4Quoter) for a ladder from $5 to $20k, measured against a $1 quote so the pool fee cancels out. It's refreshed every 10 minutes.

| Token | Label | Venue | Pool liquidity | Max buy | Basis |
|---|---|---|---|---|---|
| PQE | HOT | v2 | $4,998 | $59 | UniswapV2Router02.getAmountsOut |
| SATOSHI | NO_DATA | v2 | $5,903 | $58 | UniswapV2Router02.getAmountsOut |
| Casper | WAIT | v2 | $8,448 | $83 | UniswapV2Router02.getAmountsOut |
| MNT | WAIT | v3 | $8,961 | $170 | Uniswap QuoterV2 |
| STOCKER | NO_DATA | v3 | $16,117 | $150 | Uniswap QuoterV2 |
| GALA | NO_DATA | v3 | $18,275 | $1,000 | Uniswap QuoterV2 |
| ARB | WAIT | v3 | $18,712 | $380 | Uniswap QuoterV2 |
| KURO | WAIT | v2 | $23,352 | $220 | UniswapV2Router02.getAmountsOut |
| POL | WAIT | v3 | $23,425 | $960 | Uniswap QuoterV2 |
| MEME | UNTRUSTED | v4 | $23,928 | $240 | Uniswap V4Quoter |
| OMI | NO_DATA | v3 | $23,981 | $250 | Uniswap QuoterV2 |
| JASMY | NO_DATA | v3 | $24,735 | $2,000 | Uniswap QuoterV2 |
| PNDC | NO_DATA | v3 | $26,989 | $110 | Uniswap QuoterV2 |
| TAC | UNTRUSTED | v4 | $27,539 | $790 | Uniswap V4Quoter |
| PLUME | NO_DATA | v4 | $30,684 | $30 | Uniswap V4Quoter |
| ZRO | WAIT | v3 | $32,073 | $570 | Uniswap QuoterV2 |
| AMP | NO_DATA | v2 | $34,089 | $310 | UniswapV2Router02.getAmountsOut |
| STORJ | NO_DATA | v2 | $34,386 | $320 | UniswapV2Router02.getAmountsOut |
| APE | WAIT | v4 | $39,718 | $900 | Uniswap V4Quoter |
| RIO | NO_DATA | v3 | $50,095 | $740 | Uniswap QuoterV2 |
| zc | NO_DATA | v2 | $55,429 | $550 | UniswapV2Router02.getAmountsOut |
| STRK | HOT | v3 | $57,059 | $1,400 | Uniswap QuoterV2 |
| GNO | NO_DATA | v3 | $57,965 | $1,600 | Uniswap QuoterV2 |
| W | NO_DATA | v4 | $58,910 | $1,600 | Uniswap V4Quoter |
| CHIP | NO_DATA | v3 | $62,465 | $590 | Uniswap QuoterV2 |
| AXGT | NO_DATA | v3 | $63,583 | $93 | Uniswap QuoterV2 |
| MORPHO | WAIT | v3 | $63,998 | $2,000 | Uniswap QuoterV2 |
| XPR | WAIT | v3 | $65,511 | $3,100 | Uniswap QuoterV2 |
| SUSHI | WAIT | v2 | $65,807 | $630 | UniswapV2Router02.getAmountsOut |
| EDU | NO_DATA | v2 | $67,174 | $650 | UniswapV2Router02.getAmountsOut |
| TEL | WAIT | v3 | $72,167 | $2,000 | Uniswap QuoterV2 |
| VOW | NO_DATA | v4 | $76,156 | $1,100 | Uniswap V4Quoter |
| NYM | NO_DATA | v3 | $82,756 | $2,200 | Uniswap QuoterV2 |
| COTI | NO_DATA | v2 | $88,653 | $880 | UniswapV2Router02.getAmountsOut |
| GRT | WAIT | v2 | $89,911 | $890 | UniswapV2Router02.getAmountsOut |
| NVDAon | NO_DATA | v4 | $96,019 | $20,000 | Uniswap V4Quoter — at least $20k (largest rung tested) |
| WLD | WAIT | v3 | $97,198 | $2,500 | Uniswap QuoterV2 |

## Actions (Uniswap Trading API, read-only)

Stances: **watch** 83, **null (NO_DATA)** 61, **entry_candidate** 5, **dont_buy** 4, **no_new_position** 1.
Max size UNRESOLVED (the API's price and our pool price disagree too much): PQE.
Quoted: 86; quote errors: benchmark asset (ETH) is the quote input; not quoted (1).
The API's $1,000 route goes through our main pool for 74 of 86 quoted tokens.

| Token | Label | Max buy | $100 cost | API route ($1,000) |
|---|---|---|---|---|
| Casper | WAIT | $68 | 3.93% | 100% v2-pool 0xf1cb8901 |
| STRK | HOT | $170 | 3.02% | 15% v2-pool 0x311ce099 + 85% v3-pool/10000 0xac4fd96f |
| NAORIS | WAIT | $230 | 1.4% | 90% v4-pool/10 0x8aa4e11c > v3-pool/3000 0xc85aa0ae + 10% v4-pool/100  |
| KURO | WAIT | $230 | 1.46% | 100% v2-pool 0xe8988776 |

Tradeable labels (HOT, HOT_STRETCHED, COOLING, WAIT) get $100 and $1,000 quotes (ETH in, or USDC when the main pool is quoted in a stablecoin), the largest buy that doesn't move the price much (measured against our main pool's on-chain price, net of pool fees and token tax), the API's route compared with our main pool, suggested slippage, steps and a pre-trade cost check. HOT, HOT_STRETCHED and COOLING are re-quoted every cycle, WAIT every 30 minutes, and any token right after its label changes. COOLED gets no_new_position, UNTRUSTED dont_buy with the failing check, NO_DATA no action.

## Unresolved states

| Reading | Why | Tokens |
|---|---|---|
| buy_juice | not enough recent trading to measure buying pressure | 90 |
| continuation | too few trades in the reading window | 67 |
| short_term_fade | too few trades in the reading window | 67 |
| extension | too few trades in the reading window | 67 |
| exhaustion | too few trades in the reading window | 67 |
| short_term_fade | too few trades before or during the move | 54 |
| buy_juice | too few trades to measure buying pressure | 44 |
| continuation | too few recent trades to judge | 35 |
| buy_juice | market cap unavailable | 2 |
| liquidity_deep_check | market cap unavailable | 2 |

UNRESOLVED is never treated as positive or trusted. A newly tracked pool needs a while of price observations before the wake-up and heat readings resolve; its trade history is backfilled from on-chain logs when tracking starts.

## Leaderboards

**Hot now (HOT, strongest wake-up first):** LIT, STRK, SNOWMOON, WBTC, PQE

**Worth buying (HOT/COOLING, no derivatives caution, strongest continuation first):** LIT, WBTC, STRK, SNOWMOON, PQE

**Best this year**

| # | By 1-year return | 1y | By YTD | YTD |
|---|---|---|---|---|
| 1 | ASTEROID | +7905.0% | ASTEROID | +8208.6% |
| 2 | NEAR | +54.1% | ADI | +448.4% |
| 3 | QNT | +22.2% | NEAR | +71.1% |
| 4 | MORPHO | -1.0% | QNT | +59.1% |
| 5 | RLB | -6.0% | MORPHO | +11.2% |
| 6 | SATOSHI | -8.5% | INJ | +10.4% |
| 7 | XAUt | -10.7% | SHFL | +7.7% |
| 8 | PAXG | -11.0% | BEAM | +6.2% |
| 9 | VOW | -11.4% | VOW | +2.6% |
| 10 | BEAM | -11.9% | M87 | -7.9% |
| 11 | INJ | -16.0% | SATOSHI | -11.7% |
| 12 | SHFL | -18.6% | XAUt | -13.3% |
| 13 | SKY | -20.3% | PAXG | -13.5% |
| 14 | HEZ | -21.3% | NPC | -13.8% |
| 15 | M87 | -24.8% | SPK | -14.4% |
| 16 | QANX | -28.7% | HEZ | -19.3% |
| 17 | SPK | -30.9% | RLB | -19.4% |
| 18 | UNI | -34.3% | RNDR | -22.9% |
| 19 | NPC | -36.6% | ANDY | -25.8% |
| 20 | PEPE | -38.1% | QANX | -26.1% |
| 21 | RNDR | -38.1% | SKY | -28.0% |
| 22 | KISHU | -38.9% | PEPE | -33.0% |
| 23 | Yee | -39.5% | KISHU | -36.1% |
| 24 | OHM | -40.3% | UNI | -36.1% |
| 25 | PNDC | -42.4% | wTAO | -37.1% |

## Track record

`verdict_history` has 4095 label changes, each with the price at the call and the full readings. The scorer fills the price 1h, 6h and 24h later from `price_obs`. Hits: a HOT or HOT_STRETCHED call is a hit if the price rose, a COOLING or COOLED call is a hit if it fell.

| Label | Calls | 1h scored / hit rate | 6h | 24h |
|---|---|---|---|---|
| HOT | 494 | 443 / +43.8% | 301 / +31.9% | 0 / — |
| HOT_STRETCHED | 15 | 14 / +50.0% | 5 / +60.0% | 0 / — |
| COOLING | 15 | 14 / +64.3% | 5 / +100.0% | 0 / — |
| COOLED | 160 | 144 / +66.0% | 90 / +51.1% | 0 / — |

This is a stub until calls age past 1h, 6h and 24h.

## Ingestion, gaps and errors

- 65,419 swaps and 1,538 LP events in total. 154 open epochs, and 68,949 price observations.
- Swap source mix (last 2h): rpc:publicnode 6,498, rpc:tenderly 854
- Gaps: 0 recorded, 0 open.
- Errors logged: 0. Most recent:

## Formula notes

The readings follow Petty_Larceny_Formulas.md. Interpretation choices, reading values and gates are kept internal (`src/readings.py`, the database and the collector log); this report describes them in words only. Verdict precedence: UNTRUSTED > NO_DATA (too many readings unresolved) > COOLED > HOT_STRETCHED > COOLING > HOT > WAIT.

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
| Uniswap Trading API | 4/s (key limit measured at 6/s), at most 150 per cycle, hard stop at 14,500 per UTC day. HOT, HOT_STRETCHED and COOLING are re-quoted every cycle, WAIT every 30 min, any token at once when its label changes |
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
- **Uniswap API quotes.** Actions for tradeable labels use live Trading API quotes. The API's own `priceImpact` isn't used: we measure impact against our main pool's mid, net of route fees, tax and any fixed offset. The API routes Uniswap pools only, so PancakeSwap main pools are compared with Uniswap routes.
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

