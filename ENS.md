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
| `url` | `https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech` (live Instabox desk) |
| `agent-context` (ENSIP-26) | `HubX sells pool verdicts (TOP_PICK/SUPPLY/WAIT/AVOID) for 0.01 USDC on hedera:testnet via x402 at GET /verdict?asset=<poolId>. Ledger: HCS topic 0.0.11740064 (testnet).` |
| `agent-endpoint[web]` (ENSIP-26) | `https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech` (same as `url`) |
| `agent-endpoint[mcp]` (ENSIP-26) | `https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/mcp` (live MCP server) |
| `agent-endpoint[a2a]` (ENSIP-26) | `https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech/.well-known/agent.json` (live agent card) |
| `payment-preferences` (ENSIP-31) | Declare `hedera:testnet` test USDC `0.0.429274`, 0.01 per verdict call — encode per ENSIP-31 at https://docs.ens.domains/ensip/31 and verify by reading it back |

ERC-8004 linkage is ready: HubX Trader Agent is registered on Hedera
testnet as **agentId 319** in IdentityRegistry
`0x8004A818BFB912233c491871b3d84c89A494BD9e` (proof in
`agent-registration.json`). Once the ENS name exists:

- ENSIP-25: set the `agent-registration[...]` record for registry
  `eip155:296:0x8004A818BFB912233c491871b3d84c89A494BD9e` to agentId `319`
  (encode per ENSIP-25, verify by reading back through the resolver).
- ENSIP-28 (optional): list the trader account (`0.0.11740066`,
  `eip155:296:0x0000000000000000000000000000000000b323a2`) and desk operator
  (`0.0.11727475`) with signed consent.
- Fleet/EAC (stretch): create `trader.<name>` as a subname and delegate
  record editing to the trader key via Enhanced Access Control; only
  claim after the delegation is verified on-chain.
- MCP/A2A endpoints are live on the desk (`/mcp`,
  `/.well-known/agent.json`) — point `agent-endpoint[...]` records at the
  hosted origin once deployed.
- After setting records, rerun `npm run desk:register-agent` with
  `HUBX_AGENT_ID=319` and `HUBX_ENS_NAME=<name>` so the ERC-8004 file
  names the ENS name back.

## Verify (required before claiming in submission)

- [ ] Name resolves via Universal Resolver on Sepolia (etherscan name tab /
      ENS app read-back), records above read back exactly.
- [ ] Desk "Ledger books" section links the same HCS topic the ENS record
      names.
- [ ] Screenshot of resolved records included in the submission/demo video.

## Status

- [x] ERC-8004 registration exists (agentId 319) — ENSIP-25 record ready to set
- [x] MCP + agent-card endpoints implemented on the desk
- [x] Sepolia ETH obtained
- [x] Name registered: `hubxdesk.eth` (Sepolia, ENSv2)
- [x] Records set + verified on-chain (8/8 via Universal Resolver, incl. ENSIP-25 agent-registration → ERC-8004 agentId 319)
- [x] Name added to README + submission form
- [x] Permissioned subregistry deployed under `hubxdesk.eth` (ENSv2 manager, 2026-12-06); resolver `0xd09B533A3D2dDB654325FdDe660f687C0566f79B` deployed for `routes.hubxdesk.eth` and reused for the other lanes
- [x] Lane subnames created + resolving via Universal Resolver (verified 2026-12-06): `routes.hubxdesk.eth`, `meme.hubxdesk.eth`, `eth.hubxdesk.eth`, `price.hubxdesk.eth`, `oracle.hubxdesk.eth` (Sepolia, ENSv2) — each with owner address `0xCE88862b91bbEfAB6AfB0D46abD5050dA5177b44`, lane `url`, `agent-endpoint[web]`, `description`, shared `payment-preferences`, and lane-tailored `agent-context` read back exactly
- [ ] Fleet/EAC delegation (`trader.<name>` record-editing delegated to the trader key) — stretch only, not claimed
