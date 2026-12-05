# HubX oracle cross-check

Read-only price comparison for the Hedera tokens and SaucerSwap pools named by the routes and meme lanes. It reads `routes/out/routes.json` and `meme-hedera/out/verdicts.json`; it never changes those lanes. The output is `oracle/out/oracle.json`, written atomically after a full pass.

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
- Supra Hedera push storage `0xD02cc7a670047b6b012556A88e275c685d25e0c9`, `getSvalue(uint256)` indexes HBAR/USD 432, USDC/USD 89, SAUCE/HBAR 425, HBARX/HBAR 427, DOVU/HBAR 429. A relative quote is converted with Supra's own fresh HBAR/USD quote. Feed indexes are validated by actual contract reads. [Supra's Hedera push-network entry](https://docs.supra.com/oracles/data-feeds/push-oracle/networks) publishes a one-hour update frequency for this storage contract; the stale limit is 3,600 seconds plus 10% (3,960 seconds). The [feed index](https://docs.supra.com/oracles/data-feeds/data-feeds-index) identifies each pair but does not publish separate Hedera heartbeats. Supra's generic USDT/USD feed 48 is deliberately **not** mapped to the Hedera USDT0 token without proof that they represent the same asset.
- Chainlink Hedera HBAR/USD proxy `0xAF685FB45C12b92b5054ccb9313e135525F9b5d5`, USDC/USD proxy `0x2b358642c7C37b6e400911e4FE41770424a7349F`, and HBARX/HBAR exchange-rate proxy `0xA40687d48DdE2Be4B7c06FF2564E85D06de343b8`. All are read with `decimals()` and `latestRoundData()` via the relay. Each run reads the feed's own heartbeat from the [Chainlink Hedera directory](https://reference-data-directory.vercel.app/feeds-hedera-mainnet.json), then allows that heartbeat plus 10%. HBARX/HBAR is converted with Chainlink's own fresh HBAR/USD quote.
- CoinGecko free cached `https://api.coingecko.com/api/v3/simple/price` for HBAR, USDC, and USDT0 only. Its returned `last_updated_at` is subject to the same freshness check.

These sources and feed mappings are constants at the top of `oracle.py`. Pyth and CoinGecko retain `MAX_AGE = 300` seconds. Chainlink and Supra use their published heartbeat plus 10%; if the Chainlink directory cannot be read, that provider is excluded rather than assuming a heartbeat. A Pyth confidence width greater than 1% of price is excluded. An oracle without a usable fresh price is excluded from the median. Missing coverage is `oracle: "none"` and never a bad flag. Pool prices use the pool's own ratio and a *fresh independent* USD quote for the opposite token; if that anchor is missing, `pool_px` is null.

## Flags

`make_row()` in `oracle.py` calculates `pool_px / oracle_px - 1`, as a percentage. For ordinary tokens, absolute divergence of 1% is `WARN` and 3% is `BLOCK_SUGGESTED`. For USDC and USDT0, the thresholds are 0.30% and 0.50%. Flags are suggestions only; this module does not alter routes or meme verdicts.

The `coverage` object shows every source's price, age, and status for each token. `tokens` contains each token/pool check, its pool calculation source, oracle median, divergence, flag, and reason. A token can have several rows when it appears in several pools.

## Known limits

- Supra Hedera push feeds are checked against the published one-hour network frequency plus 10%, and Chainlink against each feed's directory heartbeat plus 10%.
- Pyth's listing is public, but its current live endpoint returns HTTP 401 without a key. No paid feed is used.
- The free CoinGecko cache can become stale or rate-limited.
- No confirmed oracle feeds are configured for gib or BONZO. Additional Chainlink Hedera feed proxies should be added only after checking the contract and a live round.
- A pool's spot price can move transiently; this is a cross-check, not an execution quote or trading instruction.
