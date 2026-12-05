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

## Run the testnet desk

The desk serves `GET /verdict?asset=<poolId>` and
`GET /v1/market?tokenId=<id>` for **0.01 Hedera testnet USDC** each.
Pool verdicts come from the mainnet SaucerSwap scorer. Payments use the
x402.org testnet facilitator, and each settled call writes one `call` event to HCS.

Generate the pool verdicts from the completed backfill before starting the desk.

```sh
node routes/run.js --input market-backfill-v2.json
```

The scorer writes `routes/out/routes.json` and a readable report. The desk
loads the saved verdict for the requested pool before offering payment.
Set `HUBX_VERDICTS_PATH` if the verdict file is stored elsewhere.

1. Create an operator account through the Hedera testnet portal and fund it
   with faucet test HBAR. Save the operator ID and DER key in the local,
   ignored `.env` file.
2. Run `npm run desk:provision`. This associates the operator with test USDC,
   creates the `hubx-ledger` topic, and creates and associates a separate buyer.
   The command stores the buyer credentials and topic ID in `.env` and prints
   the public account and topic IDs. A subsequent run uses the saved IDs.
3. Request testnet USDC from Circle for the operator and buyer using those
   public account IDs.

```dotenv
HEDERA_OPERATOR_ID=0.0.YOUR_TESTNET_ACCOUNT
HEDERA_OPERATOR_KEY=YOUR_TESTNET_DER_PRIVATE_KEY
```

The desk listens on `127.0.0.1:3000` by default.

```sh
npm ci --ignore-scripts
npm run desk:provision
npm run desk
```

Open [the HubX desk](http://127.0.0.1:3000/) to compare saved pool verdicts,
copy an x402 request, and inspect the recorded testnet purchase. The browser
loads pool summaries from the saved verdict file. Agent clients can buy the
full verdict and its scoring evidence at `/verdict`.

Once the buyer holds test USDC, use a separate terminal for the demo.

```sh
curl -i 'http://127.0.0.1:3000/verdict?asset=0.0.3951117'
npm run desk:buy -- --verdict 0.0.3951117
```

The unpaid request returns HTTP 402. The buyer checks the recipient, asset,
network, and amount before authorizing one payment. It prints the verdict,
payment and HCS submission HashScan links, the topic sequence, and a Mirror
Node link to the exact message. If HCS submission is unconfirmed, the desk
logs the payment information for follow-up.

The shared `logLedger(event)` helper supports `call`, `fee_in`, `cost_out`,
and `trade` events in the shape `{type, ts, details}`. The demo publishes
payment and asset identifiers in `details`.

### Host the desk

Install with `npm ci --ignore-scripts` and start with `npm run desk`. Set
`HUBX_HOST=0.0.0.0` and let the host supply `PORT`. Set
`HUBX_PUBLIC_ORIGIN` to the assigned HTTPS origin, such as
`https://hubx.example`, so x402 challenges identify the public request URL.
The health check is `GET /health`.

Supply the generated verdict file at `HUBX_VERDICTS_PATH`. The desk can run
with this artifact alone. Set `HEDERA_OPERATOR_ID`, `HEDERA_OPERATOR_KEY`,
and `HEDERA_HCS_TOPIC_ID` as service variables.

To test from another machine, set `HUBX_DESK_URL` to the same HTTPS origin and
`HUBX_PAY_TO` to the seller's public account ID. Use a separate funded Hedera
testnet buyer account with `npm run desk:buy`.

### Economics

| Item | Current evidence |
| --- | --- |
| Price | 0.01 Hedera testnet USDC per successful request. |
| Market data | Public SaucerSwap and Hedera reads. |
| Ledger cost | The operator paid 708,289 tinybar (0.00708289 test HBAR) to submit the verified HCS receipt. |
| Paid provider input | Pending. |
| Independent customer revenue | Pending. The recorded purchase used a builder-controlled test account. |

Track provider costs and receipts in their respective currencies. Report net
USDC after settled provider costs, and report HBAR network fees and hosting
separately until there is a measured conversion or billing basis.

### Verified testnet run

On December 5, 2026, the buyer paid 0.01 Hedera testnet USDC for pool
`0.0.3951117`. HubX returned `TOP_PICK` for SAUCE/HBAR V2 and recorded the
payment ID and verdict in HCS topic `0.0.11740064`, message 1.

- [Payment transaction](https://hashscan.io/testnet/transaction/0.0.9185802-1796447868-940891246)
- [HCS submission](https://hashscan.io/testnet/transaction/0.0.11727475-1796447878-666354604)
- [Ledger message](https://testnet.mirrornode.hedera.com/api/v1/topics/0.0.11740064/messages/1)

- [x402 network and asset support](https://docs.x402.org/core-concepts/network-and-token-support)
- [Hedera consensus message submissions](https://docs.hedera.com/native/consensus/submit-message)
- [Hedera testnet portal](https://portal.hedera.com/)
- [Hedera test HBAR faucet](https://portal.hedera.com/faucet)
- [Circle test USDC faucet](https://faucet.circle.com/)
