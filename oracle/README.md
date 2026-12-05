# HubX oracle cross-check

Read-only price comparison for the Hedera tokens and SaucerSwap pools named by the routes and meme lanes. It reads `routes/out/routes.json` and `meme-hedera/out/verdicts.json`; it never changes those lanes. The output is `oracle/out/oracle.json`, written atomically after a full pass. There is exactly **one check per pool**, expressed as token B per token A for the pair printed in that row.

## Run

From `/home/ubuntu/hubx`:

```sh
./oracle/run.sh
tmux new-session -d -s oracle './oracle/loop.sh'
```

`loop.sh` runs one pass, then waits 900 seconds. `run.sh --stdout` prints the JSON instead of writing it. The implementation needs only Python 3's standard library.

## Inputs and sources

- Pool contracts and HTS token decimals: Hedera Mirror Node `https://mainnet.mirrornode.hedera.com/api/v1/contracts/{id}` and `/tokens/{id}`.
- SaucerSwap V2 `token0()`, `token1()`, `slot0()` and V1 `getReserves()` via read-only `eth_call` on `https://mainnet.hashio.io/api`.
- Supra Hedera push storage `0xD02cc7a670047b6b012556A88e275c685d25e0c9`, `getSvalue(uint256)` indexes HBAR/USD 432, USDC/USD 89, SAUCE/HBAR 425, HBARX/HBAR 427. SAUCE/HBAR and HBARX/HBAR are compared directly as ratios. Feed indexes are validated by actual contract reads. [Supra's Hedera push-network entry](https://docs.supra.com/oracles/data-feeds/push-oracle/networks) publishes a one-hour update frequency for this storage contract; the stale limit is 3,600 seconds plus 10% (3,960 seconds). The [feed index](https://docs.supra.com/oracles/data-feeds/data-feeds-index) identifies each pair but does not publish separate Hedera heartbeats. DOVU is intentionally treated as having **no approved oracle** for this lane, per the attribution rule. Supra's generic USDT/USD feed 48 is deliberately **not** mapped to Hedera USDT0 without proof that they represent the same asset.
- Chainlink Hedera HBAR/USD proxy `0xAF685FB45C12b92b5054ccb9313e135525F9b5d5`, USDC/USD proxy `0x2b358642c7C37b6e400911e4FE41770424a7349F`, and HBARX/HBAR exchange-rate proxy `0xA40687d48DdE2Be4B7c06FF2564E85D06de343b8`. All are read with `decimals()` and `latestRoundData()` via the relay. Each run reads the feed's own heartbeat from the [Chainlink Hedera directory](https://reference-data-directory.vercel.app/feeds-hedera-mainnet.json), then allows that heartbeat plus 10%. HBARX/HBAR is converted with Chainlink's own fresh HBAR/USD quote.
- Hourly volatility for **every pool**: [Hedera Mirror Node contract logs](https://docs.hedera.com/hedera/sdks-and-apis/rest-api#contract-results-logs) at `/contracts/{id}/results/logs`. The V2 Swap event contains the post-swap `sqrtPriceX96`; the V1 Sync event contains post-event reserves. The engine reads a 48-hour window, takes the final on-chain price of each completed hour, carries that price through hours with no swap, then computes the sample standard deviation of hourly log returns in the pool ratio. At least 12 active hours are required. Ordinary pools use descending pages capped at 120; the high-volume USDC/HBAR pool requests only the latest event in each hour to avoid scanning thousands of surplus swaps. Results are cached in `oracle/out/onchain-volatility-cache.json` for one hour; a measured value may be reused for up to six hours if Mirror Node refresh fails.

These feed mappings and scan limits are constants at the top of `oracle.py`. Only Chainlink and Supra supply oracle prices. Their prices use published heartbeat plus 10%; if the Chainlink directory cannot be read, that provider is excluded rather than assuming a heartbeat. An oracle without a usable fresh price is excluded from the median. The HBAR anchor is Chainlink HBAR/USD. It is `TIGHT` only when that feed is fresh and agrees to within the existing 1% ordinary-token WARN boundary with the independent HBAR/USD price implied by deep USDC/HBAR pool `0.0.3964804` and a fresh USDC/USD oracle. If this check fails, an HBAR pair's divergence is shown but is `UNATTRIBUTED`, with no token blamed.

## Flags

`make_pool_row()` in `oracle.py` calculates `pool_ratio_b_per_a / oracle_ratio_b_per_a - 1`, as a percentage. For ordinary tokens, the allowed WARN divergence is `1% + volatility_1h_pct × sqrt(oracle_age_seconds / 3600)`; BLOCK uses `3% +` the same measured move, retaining the original 2-point gap. An unavailable volatility sample suppresses a bad flag instead of assuming zero volatility. For the USDC/USDT0 stablecoin pair, WARN stays 0.30% and BLOCK stays 0.50%. Flags are suggestions only; this module does not alter routes or meme verdicts.

The `coverage` object shows each oracle's price, age, and status for each token. `hbar_anchor` records the cross-check. `volatility` records each pool's event type, active hours, event count, and hourly estimate. `pools` contains one row per pool with the observed ratio, oracle ratio, oracle ages, divergence, attribution, age-adjusted limits, flag, and reason. DOVU, BONZO, gib, and USDT0 have `oracle: "none"` unless a confirmed feed is added. A pool with no oracle has no bad flag unless a second pool for the same pair supplies a pool-vs-pool comparison. That comparison uses the most liquid pool as reference and the same 1%/3% base thresholds. The USDC/USDT0 pool remains unflagged while USDT0 has no approved oracle.

## Known limits

- Supra Hedera push feeds are checked against the published one-hour network frequency plus 10%, and Chainlink against each feed's directory heartbeat plus 10%.
- Mirror Node logs can be sparse or temporarily unavailable. If a pool has fewer than 12 active hours in 48 hours and no recent measured cache, its hourly volatility is `UNAVAILABLE`; the lane withholds an age-adjusted bad flag for that pool.
- The volatility measure comes from the pool's own post-event ratios, so it is a market-movement allowance rather than independent price evidence.
- No approved oracle feeds are configured for DOVU, gib, or BONZO. Additional feeds should be added only after checking the contract and a live round.
- A pool's spot price can move transiently; this is a cross-check, not an execution quote or trading instruction.
