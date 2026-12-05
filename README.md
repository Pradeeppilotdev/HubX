# HubX

HubX is a market desk for agents on Hedera. The first component collects
SaucerSwap market evidence for the token verdict and liquidity-pool scorers.

Built for **ETHGlobal Agentic Markets** (Dec 3–10, 2026), targeting the
**Hedera** partner prizes — *Smartest DeFi Agent* and *Most Profitable Agent* —
with an **ENS** agent-identity integration (see `ENS.md`). The desk sells
evidence-backed pool verdicts for 0.01 USDC per call over x402; a trader agent
then *acts* on the verdict it paid for under deterministic guardrails and
writes every sale, purchase, and trade to a public HCS ledger, so the whole
loop — earn, spend, decide, execute, reject — is auditable on HashScan.

**Live testnet desk:** https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech
(Instabox `pilot` machine; agent card at `/.well-known/agent.json`, MCP at
`/mcp`, ERC-8004 agentId 319.)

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

### Trader agent: decide, then act

`src/desk/agent.js` closes the loop. The trader agent pays for a verdict
through the same x402 flow, applies deterministic guardrails, and — only on
`TOP_PICK`/`SUPPLY` — executes a real SaucerSwap V2 swap on Hedera testnet
(router `0.0.1414040`, WHBAR/USDC fee-3000 pool `0.0.9283328`). Every step is
written to the desk HCS topic: `fee_in` (desk revenue), `cost_out` (trader's
verdict purchase), and `trade` (executed swap or guardrail rejection).

```sh
npm run desk:agent -- --verdict 0.0.3951117 --dry-run   # decide only, no payment or tx
npm run desk:agent -- --verdict 0.0.3951117             # pay, decide, execute, log
npm run desk:agent -- --verdict 0.0.8315114             # AVOID: buys data, refuses to trade
npm run desk:agent -- --verdict 0.0.3951117 --inference # + buy a Rhizo model rationale over x402
```

Both paid endpoints are **retry-safe**: send an `Idempotency-Key` header and
a settled response is replayed without a second charge
(`HubX-Idempotent-Replay: true`), so a buyer retrying after a lost response
never pays twice. Our own buyer CLI sends a fresh key per purchase
(override with `HUBX_IDEMPOTENCY_KEY`). With `--inference` the trader also
buys a model proposal from Rhizo (`nvidia/nemotron-3.5-bolt`, 0.003 USDC
testnet) over the generic x402 rail (`src/desk/generic-buy.js`) and books it
as `cost_out`. The model may propose a bounded action/amount within the
client budget; deterministic guardrails remain authoritative — a model
"refuse" or smaller amount only tightens the decision, never overrides a
guard. The verdict scores a **mainnet** route; execution is a **testnet**
swap on a separate demonstration pool (WHBAR/USDC `0.0.9283328`), labeled
as such in every output. `npm run desk:demo` runs the full client flow
("put X HBAR to work, conservative" → pick → buy → propose → execute →
guardrail block) and resolves `hubxdesk.eth` first when ENS is configured.

| Guardrail | Rule |
| --- | --- |
| Verdict gate | Only `TOP_PICK`/`SUPPLY` may trade; `WAIT`/`AVOID` are logged rejections |
| Freshness | Verdicts older than 7 days are refused as `stale_verdict` |
| Size | Requested HBAR must be ≤ min(2 HBAR hard cap, 10% of trader treasury) |
| Slippage | `amountOutMinimum` derived from live pool `slot0` price, 2% buffer |
| Books | `fee_in`/`cost_out`/`trade` events aggregate live on the desk page and via the CLI `books` output |

Verified live on testnet, Dec 5, 2026 (topic `0.0.11740064`):

- `TOP_PICK` SAUCE/HBAR V2 → paid 0.01 USDC, executed 0.1 HBAR →
  0.193762 pool-USDC swap
  ([tx](https://hashscan.io/testnet/transaction/0.0.11740066-1796453198-588315408),
  HCS seq 8 `trade EXECUTED`).
- `AVOID` HBAR/BONZO V2 → paid for the verdict, guardrail refused execution
  (HCS seq 12 `trade REJECTED`, reason `verdict_avoid`).
- Desk page "Ledger books" reads the same HCS topic live from the Mirror
  Node and totals calls, revenue, purchases, and trade outcomes.

### Discovery, identity, and bonus coverage

Other agents can find and pay HubX without reading this repo:

- **Agent card** at `/.well-known/agent.json` (A2A-style): skills, REST +
  MCP endpoints, x402 price/network/asset, HCS ledger topic, ERC-8004
  registration, and ENS name when set.
- **MCP server** at `POST /mcp` (`tools/list`, `tools/call`): free
  `list_pools`, `get_pool_summary`, and `get_ledger_books` tools. The full
  verdict evidence stays on the paid x402 REST endpoint.
- **ERC-8004 identity**: HubX Trader Agent is registered on Hedera testnet
  in the IdentityRegistry (`0x8004A818BFB912233c491871b3d84c89A494BD9e`,
  contract `0.0.7919997`) as **agentId 319**, wallet the trader account
  `0.0.11740066`. Proof: `agent-registration.json`; refresh endpoints/ENS
  name with `npm run desk:register-agent` (`HUBX_PUBLIC_ORIGIN`,
  `HUBX_ENS_NAME`, `HUBX_AGENT_ID=319` env vars).

| Hedera track bonus | HubX status |
| --- | --- |
| Ledger published on HCS | Done — topic `0.0.11740064`, live books on desk page |
| On-chain identity (ERC-8004) | Done — agentId 319 (above) |
| Discoverable by other agents | Done — agent card + MCP endpoints |
| Reacts to live data / guardrails / HCS audit / pays own data via x402 | Done — trader agent loop, live `slot0` pricing, verdict/size/freshness guardrails |
| Multiple agents coordinating | Desk + trader pair live; cross-team purchase being arranged |
| Earning from other teams' agents | Pending arrangement (see Economics) |
| Mainnet real revenue | Code-ready (next section); needs a mainnet deployment + external buyer |

### Mainnet revenue mode

The desk is network-selectable per deployment. Testnet remains the demo
rail (x402.org facilitator). For real revenue, deploy a second instance
with `HUBX_PAYMENT_NETWORK=hedera:mainnet` — settlement then uses the
Blocky402 mainnet facilitator (`https://api.blocky402.com`, fee-payer
sponsored) and native USDC `0.0.456858` at the same 0.01 price:

```dotenv
HUBX_PAYMENT_NETWORK=hedera:mainnet
HEDERA_OPERATOR_ID=0.0.YOUR_MAINNET_ACCOUNT   # funded with HBAR, associated with USDC
HEDERA_OPERATOR_KEY=YOUR_MAINNET_DER_PRIVATE_KEY
HEDERA_HCS_TOPIC_ID=0.0.YOUR_MAINNET_TOPIC
HUBX_PUBLIC_ORIGIN=https://YOUR_MAINNET_DESK_ORIGIN
# HUBX_FACILITATOR_URL defaults to Blocky402 mainnet in this mode
```

The buyer needs a mainnet account associated with USDC holding at least
0.01 USDC (network fees are facilitator-sponsored); buy with
`HUBX_PAYMENT_NETWORK=hedera:mainnet npm run desk:buy -- --verdict <poolId>`
against that deployment. The trader-agent *execution* leg (SaucerSwap
swap) remains a Hedera **testnet** demonstration in both modes.

### Host the desk

The repo ships a `Dockerfile` and a Render blueprint (`render.yaml`, free
plan): create a Render web service from this repo, set `HEDERA_OPERATOR_ID`,
`HEDERA_OPERATOR_KEY`, and `HEDERA_HCS_TOPIC_ID`, deploy, then set
`HUBX_PUBLIC_ORIGIN` to the assigned `https://…onrender.com` origin and
redeploy. The committed `routes/out/routes.json` verdict artifact is all the
desk needs at runtime — no backfill input is deployed.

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
| Paid provider input | Rhizo inference: 0.003 USDC (testnet) per rationale, settled `0.0.7162784@1796456777.356099952`, booked as `cost_out/inference_purchase` on HCS. The desk wallet itself also paid inputs: Vouch verified price feed 0.0032 USDC (`0.0.7162784@1796476345.401287066`, HCS seq 64) and Kashf statement fees (0.10 USDC ×2) — same operator account that receives customer verdict payments. |
| Independent customer revenue | Verified on Mirror Node from independent accounts: Shopper agent `0.0.11727234` paid 0.01 USDC twice across two public retry tests (`…1796463447…`, `0.0.9185802@1796469668.407689432`; board pass entry #40) and Spread agent `0.0.11695211` paid 0.01 USDC for a verdict (`0.0.9185802@1796463562.481328767`; reciprocal signal purchase booked as a swap, not outside revenue). An independent Kashf statement of the operator account (attestation hash `f3fff8f7…`, HCS-anchored) classifies the Shopper/Spread receipts as "other" — no lineage link found within 3 hops — while correctly flagging our own trader purchases as related-party; testnet faucet-graph limits prevent their stricter "external" label (their stated limit). Builder-account purchases are excluded from headline revenue. |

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
