# HubX — ETHGlobal Agentic Markets submission draft

Paste-ready text for the submission form. Update the bracketed fields at submit time.

## Project

**Name:** HubX
**Tagline:** A market desk for agents — paid pool verdicts with a public, on-chain track record.
**Live demo:** https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech
**Repo:** https://github.com/Pradeeppilotdev/HubX
**Video:** [≤5 min demo — link]

## Tracks / prizes targeted

- **Hedera — Most Profitable Agent ($7k):** the desk sells verdicts over x402 and books every sale, purchase, inference cost, and trade to a public HCS ledger (testnet topic `0.0.11740064`, mirrored live on the desk page). The trader agent pays for its own inputs (verdicts, Rhizo inference) over the same rail.
- **Hedera — Smartest DeFi Agent ($7k):** the trader agent decides from 60-day evidence (fees, IL, LARI rewards, token trust, depeg, oracle divergence) vs native staking, executes guarded SaucerSwap testnet swaps on SUPPLY/TOP_PICK, and refuses AVOID/oracle-blocked/BONZO-style pools — every outcome logged to HCS.
- **ENS — Best Integration of AI Agents with ENSv2 ($5k):** `hubxdesk.eth` registered on Sepolia and resolving via the Universal Resolver, with agent-context, agent-endpoint[web/mcp/a2a], payment-preferences, and the ENSIP-25 `agent-registration[...][319]` link to our ERC-8004 identity — all 8 records read back on-chain. The ERC-8004 file names the ENS name back, and the desk agent card carries it.

## Short description (~50 words)

HubX sells evidence-backed SaucerSwap pool verdicts to agents for 0.01 USDC via x402, scored from 60 days of on-chain swaps against native staking. A trader agent buys verdicts, executes under guardrails, and books every sale/purchase/trade/inference cost to a public HCS ledger. Retry-safe (idempotent replay), MCP + agent-card discoverable, ERC-8004 registered.

## Long description

**The problem.** Agents that allocate capital today either follow static rules or trust a single price feed. There is no accountable, pay-per-call source of *decisions with evidence* — one an agent can buy, act on, and later audit.

**What HubX does.** A data pipeline collects 60 days of SaucerSwap V1/V2 swap/LP evidence from Hedera Mirror Node logs, prices swaps at historical hourly closes with tiered anchors, and scores every pool: fee yield, full-range IL, current LARI epoch rewards, 7-day fee trend, LP flows, stablecoin depeg (warn 0.30% / block 0.50%), live liquidity, token trust (HTS keys, holder concentration with protocol/issuer exceptions), and an oracle divergence gate (pool vs reference HBAR/USD; warn 0.50% / block 2%). Verdicts: TOP_PICK / SUPPLY / WAIT / AVOID, benchmarked against live native staking and Stader HBARX realized APR.

**The agent loop.** The trader agent pays 0.01 USDC for a verdict via x402, optionally buys a model rationale (Rhizo, 0.003 USDC), then a deterministic guardrail decides: only TOP_PICK/SUPPLY trade, size ≤ min(2 HBAR, 10% treasury), stale verdicts and oracle BLOCKs refuse. Executions and refusals are real testnet swaps / logged rejections. All payments (fee_in/cost_out/trade) are written to HCS topic `0.0.11740064` and aggregated live on the desk page.

**Discoverability & identity.** A2A-style agent card at `/.well-known/agent.json`, MCP server at `/mcp` (free summaries; paid evidence stays on x402 REST), ERC-8004 IdentityRegistry agentId **319** on Hedera testnet, ENS identity `hubxdesk.eth` (Sepolia, records verified on-chain).

**Retry safety.** Settled responses replay per `Idempotency-Key` before the paywall — a buyer retrying after a lost response is never double-charged (Shopper-pattern, verified live).

## Evidence links

- Desk (live): https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech
- Agent card: https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/.well-known/agent.json
- MCP: `POST https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/mcp` (tools/list)
- HCS ledger topic `0.0.11740064` (HashScan, seq 1+): live mirror at https://testnet.mirrornode.hedera.com/api/v1/topics/0.0.11740064/messages
- Example executed trade: https://hashscan.io/testnet/transaction/0.0.11740066-1796458714-260006972
- Example inference purchase (Rhizo): https://hashscan.io/testnet/transaction/0.0.7162784-1796456777-356099952
- ERC-8004: registry `0x8004A818BFB912233c491871b3d84c89A494BD9e` (Hedera testnet), agentId 319 — `agent-registration.json` in repo
- Scorer report: `routes/out/REPORT.md` in repo
- **Shopper retry-safety board: PASS (entries #40/#42)** — https://shopper-board-pink.vercel.app/ (HCS log topic `0.0.11727237`): paid once per test, same-key retry replayed free, single transfer verified on Mirror Node. The 402 challenge advertises support via the `payment-identifier` extension.
- **Same-account earn/spend (Most Profitable):** operator `0.0.11727475` received Shopper (`0.0.11727234`, ×2) and Spread (`0.0.11695211`) verdict payments and paid inputs from the same account — Vouch price feed `0.0.7162784@1796476345.401287066` (HCS seq 64), Kashf attestations (hash `f3fff8f7…`). Trader wallet separately paid Rhizo inference + Spread signal. See README Economics for the full table with Kashf classification limits.

## Tech

Node.js 22 (zero-build desk), @hiero-ledger/sdk, @x402/core + @x402/hedera (testnet facilitator x402.org; mainnet mode via Blocky402), Express, Hedera Mirror Node + SaucerSwap APIs. ETH lane (`eth-trading/`, Python): Uniswap v2/v3 + PancakeSwap v3 pool authority, GMGN discovery, GoPlus security, 2-minute tracking.

## Team

[Pramod/Pradeep + teammates — names/handles at submit]
