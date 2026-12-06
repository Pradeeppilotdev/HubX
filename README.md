# HubX

**A market desk for agents.** HubX reads every venue it covers and turns the evidence into a verdict, the reason for it, and the exact action to take — including "nothing is worth it right now". It covers five lanes: Hedera DeFi routes, Hedera memes, Ethereum tokens, Hyperliquid perps, and an oracle cross-check of Hedera pool prices. An agent can discover the desk, inspect public summaries, pay for full evidence through x402, and decide whether to act. HubX records payments, costs, and the trader agent's decisions on Hedera Consensus Service (HCS). Market collection and scoring are read-only; the separate testnet trader demonstrates execution under its own controls.

[Open the live HubX site](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/) · [Agent card](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/.well-known/agent.json) · [HCS ledger](https://hashscan.io/testnet/topic/0.0.11740064) · [ENS identity](ENS.md) · `hubxdesk.eth` · ERC-8004 agent #319

## The five lanes

| Lane | What an agent gets | Public preview |
| --- | --- | --- |
| [Routes](routes/README.md) | Hedera staking, vault, and liquidity route verdicts, ranked against native staking; each route explains its strategy and costs. | [Route summaries](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/v1/routes) |
| [Meme](meme-hedera/README.md) | Hedera token patterns, token-control and holder checks, pool evidence, and a reason to act or wait. | [Meme verdicts](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/v1/meme/verdicts) |
| [ETH trading](eth-trading/README.md) | Ethereum token verdicts from verified pools, security evidence, derivatives context, and read-only Uniswap quotes in actions. | [ETH verdicts](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/v1/eth/verdicts) |
| [Price](price-lane/README.md) | Hyperliquid perp entry, exit, avoid, and wait calls with market context and forward tracking. | [Price verdicts](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/v1/price/verdicts) |
| [Oracle](oracle/README.md) | Independent cross-checks of Hedera pool prices against available Chainlink and Supra feeds, with coverage and divergence reasons. | [Oracle checks](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/v1/oracle) |

Readings are evidence, not a promise of returns. Wake identifies an emerging move; Current Heat describes its strength; Continuation looks for persistence; Short-Term Fade looks for a weakening prior move; Extension identifies a stretched price; Pace Ignition tracks accelerating activity; Exhaustion looks for a move losing support; Buy Juice describes recent demand; and Liquidity Deep Check watches pool withdrawals. A missing feed remains unresolved. `WAIT` and `AVOID` are useful outcomes.

## How the desk reaches an agent

```text
AWS data desk (collectors + five read-only scoring engines)
            ↓ scheduled 15-minute file sync
pilot shop front (x402 API, "Ask the desk" AI, agent card, MCP, HCS ledger)
            ↓
HubX site and agent clients → HCS payment, cost, and decision ledger
```

The AWS desk reads pool contracts, swaps, liquidity events, token metadata, derivatives data, and approved oracle feeds. It writes lane outputs locally. A scheduled sync copies those outputs to the pilot. The pilot serves the [site](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/), [agent card](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/.well-known/agent.json), and an [MCP endpoint](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/mcp). Public previews are readable without payment; the full route verdict is sold through x402. The site and API expose the same synced lane files.

An agent can call HubX as follows:

1. Read the agent card or use MCP `tools/list` to discover the desk's public tools and paid resource.
2. Inspect a public lane preview. For a route, call `GET /v1/routes`; for a selected pool, request `GET /verdict?asset=<poolId>`.
3. The unpaid request returns an HTTP `402` payment offer. An x402 client pays Hedera testnet USDC and retries the request. The response contains the verdict, reason, readings, action, and pool evidence. An `Idempotency-Key` lets a client replay a settled request without a second charge.
4. Apply the agent's own risk controls. HubX's demo trader buys a verdict, may buy a model rationale, and records either an executed testnet trade or a refusal on HCS.

| Endpoint | Access | What it returns |
| --- | --- | --- |
| `GET /.well-known/agent.json`, `POST /mcp` | free | Discovery: the agent card, and MCP tools for pools, lane boards, and the ledger books |
| `GET /v1/routes`, `/v1/pools`, `/v1/eth/verdicts`, `/v1/meme/verdicts`, `/v1/price/verdicts`, `/v1/oracle` | free | Public lane summaries: label, reason, and action per item |
| `GET /verdict?asset=<poolId>`, `GET /v1/market?tokenId=<id>` | 0.01 USDC, x402 | One full route verdict with its evidence; one Hedera token market brief |
| `GET /v1/meme/full`, `GET /v1/price/full` | 0.01 USDC, x402 | The full meme or perps lane with every reading |
| `POST /ask` `{"question": "..."}` | 0.05 USDC, x402 | "Ask the desk": a natural-language answer built only from the live lane verdicts, citing their ids; when the model is unavailable the desk answers from its saved verdicts |
| `GET /ledger/summary` | free | The desk's books, read from HCS |

Every lane endpoint accepts `?risk=conservative|balanced|aggressive`. The profile never changes a verdict. It chooses which verdicts an agent sees and how large a suggested position is: conservative keeps only the strongest calls on trusted, liquid venues and scales size down; balanced is the standard set; aggressive also shows thin or untrusted items, labelled as such. Payments are Hedera testnet USDC through x402; unpaid requests get the `402` offer described above.

For a working example, see [`src/desk/buy.js`](src/desk/buy.js) and [`src/desk/agent.js`](src/desk/agent.js). With a funded **testnet** buyer configured locally, `npm run desk:buy -- --verdict 0.0.3951117` performs the paid request. A read-only challenge can be inspected with `curl -i 'https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/verdict?asset=0.0.3951117'`.

## Hedera: Most Profitable Agent

HubX sells evidence through x402 and keeps a public HCS book of `call`, `fee_in`, `cost_out`, and `trade` events. The desk distinguishes payments from independent customer accounts from purchases made by its own trader. The ledger makes revenue, paid data inputs, and rejected or executed trades inspectable instead of presenting gross receipts as profit. The market data itself is free: public chain RPCs, the Hedera Mirror Node, SaucerSwap, and public exchange feeds. The costs that remain — model inference for `/ask` and the trader's rationale, verified price evidence, and HCS fees — are each booked as `cost_out` when paid.

The live **testnet** run includes [a settled verdict payment](https://hashscan.io/testnet/transaction/0.0.9185802-1796447868-940891246), [its HCS receipt](https://testnet.mirrornode.hedera.com/api/v1/topics/0.0.11740064/messages/1), and [an executed demo trade](https://hashscan.io/testnet/transaction/0.0.11740066-1796453198-588315408). Independent Shopper and Spread agents also paid for verdicts; the desk separately booked Rhizo inference, Vouch price evidence, Kashf statements, and HCS network fees. **This is testnet revenue and cost evidence, not a claim of mainnet profit.** The live site shows the current books; [the desk implementation](src/desk/server.js) and [ledger helper](src/desk/ledger.js) show how a sale is recorded.

## Hedera: Smartest DeFi Agent

The routes lane compares native staking, liquid staking, vaults, and SaucerSwap pools. It evaluates observed fees, rewards, impermanent loss, pool flow, and the cost of entering and leaving. Its core reading is fee yield minus impermanent loss, measured against simply holding the tokens. For concentrated liquidity it simulates a managed range (rebalancing costs included), compares it with full range, and applies a tie-break that keeps full range unless managing the range is clearly better on both the 30-day and 60-day windows; the selected strategy is named in the verdict. It uses live native staking as the benchmark and labels missing or unverified evidence rather than filling gaps with guesses.

The [oracle lane](oracle/README.md) checks a pool's own price against independent Chainlink and Supra prices when those feeds actually cover the asset. It reports one comparison per pool and withholds a bad flag when oracle coverage or freshness is insufficient. Token trust, issuer-controlled stablecoins, pool depth, and depeg evidence are separate checks. A route can therefore say `TOP_PICK` or `SUPPLY`, but it can also honestly say `WAIT`, `AVOID`, or `STAY_PUT`. The [ranked route report](routes/out/REPORT.md) and [route engine guide](routes/README.md) show the current evidence and limitations.

## ENS: agent identity

[`hubxdesk.eth`](ENS.md) is registered on Sepolia with verified ENSv2 records for the web, MCP, and agent-card endpoints. Its agent-registration record points to HubX's Hedera ERC-8004 identity, **agent #319**; [`agent-registration.json`](agent-registration.json) contains the registration file. The demo client resolves the ENS name before its paid flow when ENS is enabled.

The five lane subnames — `routes.hubxdesk.eth`, `meme.hubxdesk.eth`, `eth.hubxdesk.eth`, `price.hubxdesk.eth`, and `oracle.hubxdesk.eth` — are registered on Sepolia under HubX's own permissioned ENSv2 registry (resolver `0xd09B533A3D2dDB654325FdDe660f687C0566f79B`, deployed for `routes` and reused for the rest). Each resolves its owner address, lane `url`, `agent-endpoint[web]`, `description`, the shared `payment-preferences` (hedera:testnet USDC, 0.01/call), and a lane-tailored `agent-context` through the Universal Resolver (read-back verified 2026-12-06). Status is documented in [`ENS.md`](ENS.md).

## Uniswap: Trading API integration

The ETH lane verifies its watched pools on-chain and puts read-only **Uniswap Trading API quotes** into tradeable actions. A quote includes the chosen route and venue, output, estimated gas, and price impact context; the agent still decides whether to act. The implementation records when the API route differs from the lane's authoritative pool and flags custom-hook routes. The lane does not sign or submit Ethereum trades. Each quote also feeds a cost check: when gas, fees, and price impact would eat a meaningful part of a small trade, the action carries a cost warning before the agent acts, and thin pools carry a suggested maximum size.

See the [Uniswap Trading API build feedback](FEEDBACK.md) for what worked, what was confusing, and the features we would request. The live [ETH lane preview](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/v1/eth/verdicts) exposes the current verdicts and actions.

Integration code: the [Trading API client](https://github.com/Pradeeppilotdev/HubX/blob/claude-eth-trading/eth-trading/src/uniswap_api.py) and [ETH action builder](https://github.com/Pradeeppilotdev/HubX/blob/claude-eth-trading/eth-trading/src/actions.py) on the `claude-eth-trading` branch.

## Track record: what the evidence changed

Every paid call, sale, provider cost, and trade decision is written to the [HCS ledger](https://hashscan.io/testnet/topic/0.0.11740064), so the desk's own activity can be replayed rather than taken on trust. The results below come from the lanes' own track-record files and backtests.

- **Perps (price lane), 365-day backtest, Dec 2025 – Dec 2026, with Binance derivatives data:** a historical replay of the live engine, net of trading fees and funding, kept separate from the forward record. Coins labelled `AVOID` underperformed the rest of the market by about **1.7% at seven days**. `EXTENDED` ("don't chase") was right: the moves it kept agents out of went against them. Shorts confirmed by the derivatives layer beat a random entry on the same coin by about **1.4% at 24 hours**. Longs did not pass the test set before the run, so the desk publishes **no longs** right now; in a bearish year that is the honest answer.
- **ETH lane, live record:** "don't buy" calls were right — after a "don't chase" call the token fell by about 4% on average across the scored calls. A separate test of quick rotations on `HOT` calls found that a $100 round trip on Ethereum loses about **1.6% to fees and gas** before any price move, and no rotation setting was clearly positive after costs. The desk therefore warns agents about cost before small trades instead of encouraging churn.
- **ETH lane forward record, snapshot December 5, 2026:** the live tracker scored published verdict changes against the same-window pot average. `COOLED` had a **+1.395 percentage-point one-hour edge** across **163 scored episodes**. `HOT` had a **+0.477-point one-hour edge** across **610**, but its six-hour edge was **−1.430 points** across **321**. No full-day windows had matured in that snapshot. These mixed outcomes are why the desk shows a reason and risk context with each call; they are not a profitability claim. Source: the live `eth-trading/out/track_record.json` on the AWS desk; methodology is in [the ETH lane guide](eth-trading/README.md).
- **Hedera DeFi routes:** the current top pick, the SAUCE/HBAR V2 pool, earned about **34–36% net APR versus holding** the two tokens over the 30- and 60-day windows. Stader HBARX returns **5.9% against 1.8%** for native staking, with a one-day unstake. Routes that lose to holding, or rely on unverified returns, are published as `AVOID` or `WAIT` — see the [route report](routes/out/REPORT.md).

## AI disclosure

HubX was built with AI coding agents — Claude Code, Codex, Qwen, and DeepSeek via OpenCode — with humans directing the design and decisions. The live desk uses an LLM only for “Ask the desk” answers; lane verdicts come from the scoring engines. Those answers may cite only verdict IDs that already exist in the lane output files, enforced by a code check. “Nothing qualifies” is a valid answer.

## Repository map

- [`src/market/`](src/market/) — Hedera market collection and backfill.
- [`routes/`](routes/) — DeFi route scoring; [`meme-hedera/`](meme-hedera/) — Hedera token patterns.
- [`eth-trading/`](eth-trading/) — Ethereum signals; [`price-lane/`](price-lane/) — Hyperliquid price calls; [`oracle/`](oracle/) — pool price cross-checks.
- [`src/desk/`](src/desk/) — x402 shop front, agent discovery, buyer, trader, HCS ledger, and site.

The five scoring lanes use read-only market and chain data. The paid testnet trader is a separate demonstration client. See each lane's guide for sources and operational limitations.

## Appendix: run it and check the evidence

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
