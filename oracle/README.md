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
- Pyth Hermes feed listing and live prices: `https://hermes.pyth.network/v2/price_feeds` and `/v2/updates/price/latest`. Listings exist for HBAR, USDC, and USDT0. The live endpoint currently requires a key, so it is marked `UNAVAILABLE` without a key; no key is stored or requested.
- Supra Hedera push storage `0xD02cc7a670047b6b012556A88e275c685d25e0c9`, `getSvalue(uint256)` indexes HBAR/USD 432, USDC/USD 89, SAUCE/HBAR 425, HBARX/HBAR 427. SAUCE/HBAR and HBARX/HBAR are compared directly as ratios. Feed indexes are validated by actual contract reads. [Supra's Hedera push-network entry](https://docs.supra.com/oracles/data-feeds/push-oracle/networks) publishes a one-hour update frequency for this storage contract; the stale limit is 3,600 seconds plus 10% (3,960 seconds). The [feed index](https://docs.supra.com/oracles/data-feeds/data-feeds-index) identifies each pair but does not publish separate Hedera heartbeats. DOVU is intentionally treated as having **no approved oracle** for this lane, per the attribution rule. Supra's generic USDT/USD feed 48 is deliberately **not** mapped to Hedera USDT0 without proof that they represent the same asset.
- Chainlink Hedera HBAR/USD proxy `0xAF685FB45C12b92b5054ccb9313e135525F9b5d5`, USDC/USD proxy `0x2b358642c7C37b6e400911e4FE41770424a7349F`, and HBARX/HBAR exchange-rate proxy `0xA40687d48DdE2Be4B7c06FF2564E85D06de343b8`. All are read with `decimals()` and `latestRoundData()` via the relay. Each run reads the feed's own heartbeat from the [Chainlink Hedera directory](https://reference-data-directory.vercel.app/feeds-hedera-mainnet.json), then allows that heartbeat plus 10%. HBARX/HBAR is converted with Chainlink's own fresh HBAR/USD quote.
- CoinGecko free cached `https://api.coingecko.com/api/v3/simple/price` for HBAR, USDC, and USDT0 only. Its returned `last_updated_at` is subject to the same freshness check.
- Measured 1-hour volatility: free [GeckoTerminal hourly OHLCV](https://api.geckoterminal.com/docs/index.html) at `https://api.geckoterminal.com/api/v2/networks/hedera-hashgraph/pools/{evm_address}/ohlcv/hour?aggregate=1&limit=168&currency=token`. The reference pools are SAUCE/HBAR V2 `0.0.3951117` and HBARX/HBAR `0.0.3961531`. The standard deviation of consecutive hourly log returns in the pool ratio is computed from at least 24 observations. The measured result is cached in `oracle/out/volatility-cache.json` for one hour, with a six-hour maximum fallback if a refresh fails.

These sources and feed mappings are constants at the top of `oracle.py`. Pyth and CoinGecko retain `MAX_AGE = 300` seconds. Chainlink and Supra use their published heartbeat plus 10%; if the Chainlink directory cannot be read, that provider is excluded rather than assuming a heartbeat. A Pyth confidence width greater than 1% of price is excluded. An oracle without a usable fresh price is excluded from the median. The HBAR anchor is Chainlink HBAR/USD. It is `TIGHT` only when that feed is fresh and agrees to within the existing 1% ordinary-token WARN boundary with the independent HBAR/USD price implied by deep USDC/HBAR pool `0.0.3964804` and a fresh USDC/USD oracle. If this check fails, an HBAR pair's divergence is shown but is `UNATTRIBUTED`, with no token blamed.

## Flags

`make_pool_row()` in `oracle.py` calculates `pool_ratio_b_per_a / oracle_ratio_b_per_a - 1`, as a percentage. For ordinary tokens, the allowed WARN divergence is `1% + volatility_1h_pct × sqrt(oracle_age_seconds / 3600)`; BLOCK uses `3% +` the same measured move, retaining the original 2-point gap. An unavailable volatility sample suppresses a bad flag instead of assuming zero volatility. For the USDC/USDT0 stablecoin pair, WARN stays 0.30% and BLOCK stays 0.50%. Flags are suggestions only; this module does not alter routes or meme verdicts.

The `coverage` object shows every source's price, age, and status for each token. `hbar_anchor` records the cross-check. `volatility` records its source, sample size, and hourly estimate. `pools` contains one row per pool with the observed ratio, oracle ratio, oracle ages, divergence, attribution, age-adjusted limits, flag, and reason. DOVU, BONZO, and gib have `oracle: "none"` and no bad flag unless a second pool for the same pair supplies a pool-vs-pool comparison. That comparison uses the most liquid pool as reference and the same 1%/3% base thresholds.

## Known limits

- Supra Hedera push feeds are checked against the published one-hour network frequency plus 10%, and Chainlink against each feed's directory heartbeat plus 10%.
- Pyth's listing is public, but its current live endpoint returns HTTP 401 without a key. No paid feed is used.
- The free CoinGecko cache can become stale or rate-limited.
- The GeckoTerminal volatility estimate comes from SaucerSwap pool history. It measures typical movement in the pair ratio; it is not an independent oracle. If its candles are unavailable and no recent cache exists, the lane withholds WARN/BLOCK for that pair.
- No approved oracle feeds are configured for DOVU, gib, or BONZO. Additional feeds should be added only after checking the contract and a live round.
- A pool's spot price can move transiently; this is a cross-check, not an execution quote or trading instruction.
