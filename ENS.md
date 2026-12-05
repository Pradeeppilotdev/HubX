# HubX ENS identity

Goal: give the HubX desk/trader agent a resolvable ENSv2 name that other
agents and judges can find, verify, and pay — for the ENS partner prize
(*Best Integration of AI Agents with ENSv2*) at ETHGlobal Agentic Markets.
This file is the registration checklist; records are only claimed once set
and read back through a resolver.

## Name

- Primary candidate: `hubxdesk.eth` (check availability; fallbacks:
  `hubxagents.eth`, `hubx-desk.eth`)
- Registrar: ENS app on **Sepolia** (ENSv2). Needs a wallet with Sepolia ETH
  (faucet: https://www.sepoliafaucet.com or QuickNode faucet).
- Owner address: the operator wallet that also controls the Hedera testnet
  operator account `0.0.11727475` (publish the mapping in the submission).

## Records to set (after registration)

| Key | Value |
| --- | --- |
| `description` | HubX desk — x402-paid SaucerSwap pool verdicts scored from 60 days of Hedera evidence. Trader agent acts under guardrails; every step on HCS. |
| `url` | Hosted desk origin, e.g. `https://hubx-desk.onrender.com` (fill after deploy) |
| `agent-context` (ENSIP-26) | `HubX sells pool verdicts (TOP_PICK/SUPPLY/WAIT/AVOID) for 0.01 USDC on hedera:testnet via x402 at GET /verdict?asset=<poolId>. Ledger: HCS topic 0.0.11740064 (testnet).` |
| `agent-endpoint[web]` (ENSIP-26) | Hosted desk origin (same as `url`) |
| `payment-preference` (ENSIP-31) | Declare `hedera:testnet` test USDC `0.0.429274`, 0.01 per verdict call — encode per ENSIP-31 at https://docs.ens.domains/ensip/31 and verify by reading it back |

Optional if time permits: ENSIP-28 `accounts[...]` for the trader account
`0.0.11740066` with signed consent, and ENSIP-25 `agent-registration[...]`
once an ERC-8004 registration exists. Do not set records HubX cannot honor
(e.g. no MCP/A2A endpoint is claimed — the desk is REST + x402 today).

## Verify (required before claiming in submission)

- [ ] Name resolves via Universal Resolver on Sepolia (etherscan name tab /
      ENS app read-back), records above read back exactly.
- [ ] Desk "Ledger books" section links the same HCS topic the ENS record
      names.
- [ ] Screenshot of resolved records included in the submission/demo video.

## Status

- [ ] Sepolia ETH obtained
- [ ] Name registered
- [ ] Records set + verified
- [ ] Name added to README + submission form
