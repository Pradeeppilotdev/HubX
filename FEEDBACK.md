# Uniswap integration feedback — HubX ETH lane

Context: our `eth-trading` lane scores Ethereum-mainnet tokens from GMGN discovery
through factory-verified Uniswap (v2/v3, plus PancakeSwap v3) and now v4 pools,
with GoPlus security gates. This file is linked from the Uniswap Developer
Feedback Form for the Agentic Markets prize.

## What worked

- **Factory-verified pool authority** is the right primitive: resolving pools
  only through approved factories and checking `factory()` + `token0()` on-chain
  meant every verdict's price/liquidity came from a provable venue. 32 of 191
  discovery candidates were rejected for having no approved pool — mostly
  Uniswap v4-only liquidity, which the lane initially couldn't measure.
- **Direct RPC `eth_getLogs`** over public nodes was more reliable than the
  subgraph at our cadence (2-minute cycles, ~150-token pot): the subgraph
  rate-limited silently, RPC 429s at least signal backoff/cooldown. We now
  pace per-provider and treat subgraph as fallback.
- **v4 venue module** (added late in the week) closed most of the coverage gap;
  sticky-pool logic (switch only when a venue is 25% deeper) stopped epoch churn.

## What hurt

- **No self-serve API key during the event.** Without a Uniswap API key every
  `action` stayed `null` ("quote unavailable: no API key") for most of the week —
  the lane could verdict but not quote. A hackathon-scoped key issued at
  registration (or a documented testnet quote sandbox) would have kept the
  execution leg alive.
- **v4 discovery is still the blind spot.** Factory enumeration covers v2/v3
  well; v4 pools need PoolManager event scanning, which is heavier and arrived
  last. A canonical v4 pool-discovery endpoint/feed would help every lane like ours.
- **Rate-limit semantics differ per provider** (Graph vs public RPCs): no shared
  backoff signal meant we burned budget discovering limits empirically.
- **Quote-vs-execute gap:** read-only quotes were easy; the lane never got to
  test whether quoted prices survived submission at pot scale.

## Requests

1. Self-serve hackathon API keys at registration, scoped read-only.
2. A published v4 pool-discovery feed (or documented PoolManager scan pattern).
3. Unified rate-limit headers across Graph/RPC endpoints.
4. A testnet quote sandbox mirroring mainnet response shapes.

Submitted with the HubX ETHGlobal Agentic Markets entry (Hedera + ENS partner tracks; Uniswap integration via the eth-trading lane above).
