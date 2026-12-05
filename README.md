# HubX

HubX is a market desk for agents on Hedera. The first component collects
SaucerSwap market evidence for the token verdict and liquidity-pool scorers.

## Run the market snapshot

Requires Node.js 22 or newer. The market snapshot uses public read endpoints
and runs with the Node.js standard library.

```sh
npm run market:snapshot -- --hours 2
node src/market/cli.js > market-snapshot.json
npm run market:snapshot -- --network testnet --tokens 0.0.1183558 --hours 2
npm test
```

Mainnet watches SAUCE, DOVU, gib, BONZO, and HBARX by default. Use
`--tokens` with a comma-separated list of up to ten Hedera token IDs.
The default lookback is 24 hours. `--max-pages` controls the Mirror Node
page limit per pool and defaults to 12.

## Data for the scorers

Import `readMarketSnapshot` from `src/market/snapshot.js` to retrieve the
same object used by the CLI.

| Field | Meaning |
| --- | --- |
| `tokens` | Current USD price, timestamped five-minute candles, total supply, and the representative pool contract ID. `totalSupplyValueUsd` uses total token supply. |
| `pools` | SaucerSwap V1/V2 pools selected by highest calculable USD liquidity for each watched token. A shared pool appears once. |
| `pools[].events` | Pool swaps, liquidity mints, and liquidity burns in consensus order. Positive `deltaA` and `deltaB` represent amounts entering the pool, in smallest units. A V2 burn records position liquidity removal, with token collection potentially occurring separately. |
| `pools[].eventWindowComplete` | Whether the Mirror Node cursor was exhausted within the page budget. Treat activity and LP flow in a capped window as partial. |
| `notionalUsdAtSnapshotPrice` | Approximate USD value of a swap's sold side using the snapshot's current price. |

Event coverage is for the selected pools. A routed transaction may emit multiple
swap logs, each representing one hop. A pool's USD liquidity is unavailable
when either reserve is negative or its price is missing. The source amount is
still present so the scorer can explain the gap.

`readTransactionPayer` looks up the Hedera payer account by consensus timestamp
when a signal needs account-level evidence. The pool event retains its
transaction hash and log index.

## Backfill 60 days

```sh
npm run market:backfill -- --end 2026-12-04 --output market-backfill.json
```

`--end` is the exclusive UTC date and defaults to the start of the current UTC
day. The backfill uses the same pool selection as the snapshot and keeps those
pools fixed for the full window. The output includes decoded swaps, liquidity
events, daily pool totals, and `reports.last60Days` and `reports.last30Days`.
Both reports summarize the same collected history. Volume is per pool, so each
swap hop contributes to the pool that emitted it. The output file is replaced
after the full backfill succeeds.

To add the mainnet HBAR/USDC and HBAR/SAUCE V2 pools and the current LARI epoch:

```sh
nohup npm run market:backfill -- --extend market-backfill.json --output market-backfill-v2.json >market-backfill-v2.log 2>&1 &
```

The command prints the discovered pool IDs before it reads their history and
reports progress after each pool-day. Rerunning the same command reuses
completed pool-days from `.hubx-backfill-cache`. It appends both pools and
their 30- and 60-day report rows to the existing data.
`rewards` contains the current epoch's UTC dates and per-pool allocations in
whole tokens. Pools outside LARI have null allocations. V2 pools with no weight
for a reward currency have zero allocation.

USD volume uses on-chain token amounts and the last completed hourly USD close.
Anchors use Hedera token IDs. HBAR, WHBAR, and native USDC have priority over
other supported anchors. If both sides have prices from the same tier, their
valuations are averaged once. Every priced swap records its candle and pricing
basis. Reported SaucerSwap volume fields are excluded throughout the backfill.

Each report counts unpriced swaps. A day with swaps and no prices has a null
USD volume. A quiet day has zero volume. If only some swaps are priced, volume
is the subtotal of priced swaps. The command exits with an error when it
can't exhaust a Mirror Node segment, so a truncated window never yields a report.

## Score Hedera liquidity routes

From the HubX root, score the completed V2 backfill.

```sh
node routes/run.js --input market-backfill-v2.json
```

The scorer combines the saved LARI epoch with 30- and 60-day pool history and
live Hedera evidence. It writes `routes/out/routes.json` and
`routes/out/REPORT.md`. See [the route engine guide](routes/README.md) for
verdict rules and data limitations.

## Technical references

- [ETHGlobal Agentic Markets prize resources](https://ethglobal.com/events/agenticmarkets/prizes/)
- [SaucerSwap REST API](https://docs.saucerswap.finance/api-reference/overview)
- [SaucerSwap contract deployments](https://docs.saucerswap.finance/developers/contracts)
- [SaucerSwap volume methodology](https://orderbook.saucerswap.finance/blog/permissionless-v2-pool-creation#how-we-measure-trading-volume)
- [Hedera Mirror Node REST API](https://docs.hedera.com/reference/rest-api)
