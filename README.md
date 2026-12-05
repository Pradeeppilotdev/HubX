# HubX

**A market desk for agents.** HubX turns market evidence into verdicts with plain-English reasons and suggested actions across five lanes. An agent can discover the desk, inspect public summaries, pay for full evidence through x402, and decide whether to act. HubX records payments, costs, and the trader agent's decisions on Hedera Consensus Service (HCS). Market collection and scoring are read-only; the separate testnet trader demonstrates execution under its own controls.

[Open the live HubX site](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/) · [Agent card](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/.well-known/agent.json) · [HCS ledger](https://hashscan.io/testnet/topic/0.0.11740064) · [ENS identity](ENS.md)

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
AWS data desk (five read-only scoring lanes)
            ↓ scheduled 15-minute file sync
pilot x402 shop front (public summaries, paid full evidence, agent card, MCP)
            ↓
HubX site and agent clients → HCS payment, cost, and decision ledger
```

The AWS desk reads pool contracts, swaps, liquidity events, token metadata, derivatives data, and approved oracle feeds. It writes lane outputs locally. A scheduled sync copies those outputs to the pilot. The pilot serves the [site](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/), [agent card](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/.well-known/agent.json), and an [MCP endpoint](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/mcp). Public previews are readable without payment; the full route verdict is sold through x402. The site and API expose the same synced lane files.

An agent can call HubX as follows:

1. Read the agent card or use MCP `tools/list` to discover the desk's public tools and paid resource.
2. Inspect a public lane preview. For a route, call `GET /v1/routes`; for a selected pool, request `GET /verdict?asset=<poolId>`.
3. The unpaid request returns an HTTP `402` payment offer. An x402 client pays Hedera testnet USDC and retries the request. The response contains the verdict, reason, readings, action, and pool evidence. An `Idempotency-Key` lets a client replay a settled request without a second charge.
4. Apply the agent's own risk controls. HubX's demo trader buys a verdict, may buy a model rationale, and records either an executed testnet trade or a refusal on HCS.

For a working example, see [`src/desk/buy.js`](src/desk/buy.js) and [`src/desk/agent.js`](src/desk/agent.js). With a funded **testnet** buyer configured locally, `npm run desk:buy -- --verdict 0.0.3951117` performs the paid request. A read-only challenge can be inspected with `curl -i 'https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/verdict?asset=0.0.3951117'`.

## Hedera: Most Profitable Agent

HubX sells evidence through x402 and keeps a public HCS book of `call`, `fee_in`, `cost_out`, and `trade` events. The desk distinguishes payments from independent customer accounts from purchases made by its own trader. The ledger makes revenue, paid data inputs, and rejected or executed trades inspectable instead of presenting gross receipts as profit.

The live **testnet** run includes [a settled verdict payment](https://hashscan.io/testnet/transaction/0.0.9185802-1796447868-940891246), [its HCS receipt](https://testnet.mirrornode.hedera.com/api/v1/topics/0.0.11740064/messages/1), and [an executed demo trade](https://hashscan.io/testnet/transaction/0.0.11740066-1796453198-588315408). Independent Shopper and Spread agents also paid for verdicts; the desk separately booked Rhizo inference, Vouch price evidence, Kashf statements, and HCS network fees. **This is testnet revenue and cost evidence, not a claim of mainnet profit.** The live site shows the current books; [the desk implementation](src/desk/server.js) and [ledger helper](src/desk/ledger.js) show how a sale is recorded.

## Hedera: Smartest DeFi Agent

The routes lane compares native staking, liquid staking, vaults, and SaucerSwap pools. It evaluates observed fees, rewards, impermanent loss, pool flow, and the cost of entering and leaving. For concentrated liquidity it compares full range with managed range and names the selected strategy. It uses live native staking as the benchmark and labels missing or unverified evidence rather than filling gaps with guesses.

The [oracle lane](oracle/README.md) checks a pool's own price against independent Chainlink and Supra prices when those feeds actually cover the asset. It reports one comparison per pool and withholds a bad flag when oracle coverage or freshness is insufficient. Token trust, issuer-controlled stablecoins, pool depth, and depeg evidence are separate checks. A route can therefore say `TOP_PICK` or `SUPPLY`, but it can also honestly say `WAIT`, `AVOID`, or `STAY_PUT`. The [ranked route report](routes/out/REPORT.md) and [route engine guide](routes/README.md) show the current evidence and limitations.

## ENS: agent identity

[`hubxdesk.eth`](ENS.md) is registered on Sepolia with verified ENSv2 records for the web, MCP, and agent-card endpoints. Its agent-registration record points to HubX's Hedera ERC-8004 identity, **agent #319**; [`agent-registration.json`](agent-registration.json) contains the registration file. The demo client resolves the ENS name before its paid flow when ENS is enabled.

The intended per-lane names are `routes.hubxdesk.eth`, `meme.hubxdesk.eth`, `eth.hubxdesk.eth`, `price.hubxdesk.eth`, and `oracle.hubxdesk.eth`. They identify separate desk capabilities under one parent identity. **Those subnames are a naming plan; this README does not claim they have been registered or resolved.** The verified parent records and their status are documented in [`ENS.md`](ENS.md).

## Uniswap: Trading API integration

The ETH lane verifies its watched pools on-chain and puts read-only **Uniswap Trading API quotes** into tradeable actions. A quote includes the chosen route and venue, output, estimated gas, and price impact context; the agent still decides whether to act. The implementation records when the API route differs from the lane's authoritative pool and flags custom-hook routes. The lane does not sign or submit Ethereum trades.

See the [Uniswap Trading API build feedback](eth-trading/FEEDBACK.md) for what worked, what was confusing, and the features we would request. The live [ETH lane preview](https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/v1/eth/verdicts) exposes the current verdicts and actions.

## Track record: what the evidence changed

- **Price-lane offline backtest:** `AVOID` beat the market by **1.7% at seven days**. `EXTENDED` correctly warned against chasing. A `BUY_ZONE` based on price alone failed. The operational lesson is to require derivatives confirmation before treating that label as an entry. This is a backtest result, separate from the forward record, and is the project owner's supplied result.
- **ETH lane forward record, snapshot December 5, 2026:** the live tracker scored published verdict changes against the same-window pot average. `COOLED` had a **+1.395 percentage-point one-hour edge** across **163 scored episodes**. `HOT` had a **+0.477-point one-hour edge** across **610**, but its six-hour edge was **−1.430 points** across **321**. No full-day windows had matured in that snapshot. These mixed outcomes are why the desk shows a reason and risk context with each call; they are not a profitability claim. Source: the live `eth-trading/out/track_record.json` on the AWS desk; methodology is in [the ETH lane guide](eth-trading/README.md).

## Repository map

- [`src/market/`](src/market/) — Hedera market collection and backfill.
- [`routes/`](routes/) — DeFi route scoring; [`meme-hedera/`](meme-hedera/) — Hedera token patterns.
- [`eth-trading/`](eth-trading/) — Ethereum signals; [`price-lane/`](price-lane/) — Hyperliquid price calls; [`oracle/`](oracle/) — pool price cross-checks.
- [`src/desk/`](src/desk/) — x402 shop front, agent discovery, buyer, trader, HCS ledger, and site.

The five scoring lanes use read-only market and chain data. The paid testnet trader is a separate demonstration client. See each lane's guide for sources and operational limitations.
