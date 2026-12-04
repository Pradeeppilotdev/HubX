# HubX DeFi route engine

Requires Node.js 22 or later. The scorer only reads the supplied backfill and public mainnet endpoints. It never uses a wallet or sends a transaction.

```sh
node routes/run.js --input market-backfill.json
```

The command writes `routes/out/routes.json` and `routes/out/REPORT.md`. Place the supplied 60-day file at `routes/market-backfill.json`, at the repository root, or pass its absolute path with `--input`. The repository ignores `market-backfill.json`, so the input is not committed. With no `--input`, the CLI prefers `market-backfill-v2.json` over `market-backfill.json`, searching the current directory, `routes/`, then `routes/input/`. An explicit `--input` path takes precedence.

Each verdict uses the shared `id`, `lane`, `asset`, `chain`, `label`, `reason`, `readings`, `action`, and `ts` shape. Missing numbers are `null` with a nearby `PENDING_DATA` or `UNVERIFIED` status. No reward, yield, price impact, or token trust flag is invented.

## Calculations

- 30-day and 60-day swap prices are the medians of the first and last ten decoded swap prices. Full-range impermanent loss is `2√k/(1+k) − 1`.
- LP fee yield is window volume × pool fee × 5/6 ÷ current pool TVL. The current epoch's LARI allocation is annualized over the epoch, valued using prices in the backfill. It is a projection, not realized historical rewards.
- The V2 simulation starts at entry price ±20%, recenters when a swap reaches 20% of either half-range from its edge (±16% of center), and charges one pool-tier swap fee on half the position per recenter. It credits fees only for in-range observed swaps. Swap events do not reveal exact elapsed time in range or concentrated-liquidity inventory returns, so those fields remain unverified. The reported managed net proxy combines simulated fees, recenter cost, current reward projection, and full-range IL; it is not a realized V2 return.
- LP mint/burn flows use signed token deltas valued at snapshot prices. V2 burn/collection accounting can be incomplete. The 24-hour flow gate uses that estimate and is labelled as such.
- Token trust comes from Hedera Mirror Node HTS keys, supply type, creation timestamp, and the ten largest holders after excluding identified pools, treasuries, and staking contracts. The backfill's HBAR pool token is WHBAR `0.0.1456986`, distinct from native HBAR staking. A wipe, freeze, or pause key, an infinite-mint supply key, or a top-ten share above 50% makes that token untrusted. Each token is resolved independently. The holder-share denominator is total supply minus excluded balances; an unknown holder identity is counted. Live pool token balances valued at backfill prices below $50,000 and estimated 24-hour outflow above 25% of snapshot TVL block supply.
- Each pool records its selected strategy. V2 compares the 30-day full-range net APR with a managed-range proxy. The proxy uses full-range impermanent loss because exact concentrated-liquidity inventory P&L is unavailable, so a higher proxy alone does not make the pool a verified supply recommendation.
- Native staking APR uses the highest eligible-node daily reward rate from Mirror Node, annualized; 3.2% is used only when the live read fails and is labelled `UNVERIFIED`.
- Break-even days remain `PENDING_DATA` until position size, entry/exit hops, executable price impact, and network fees are known. The formula is `365 × round-trip cost / (strategy APR − benchmark APR)`.

The engine accepts a future backfill with additional pools. A `rewards` section can provide per-pool `aprPct` or `rewardAprPct`, or `allocationUsd`/`rewardUsd`/`valueUsd` together with `epochDays`; entries may be keyed by contract ID or listed under `pools` or `allocations`. It uses the live LARI endpoint for pools without a usable input reward entry. Unrecognized reward fields stay `PENDING_DATA`.

The Stader read calls `getExchangeRate()` and `decimals()` on stake manager `0.0.1412503`, identified in the DefiLlama Hedera adapter and checked against Mirror Node. The research document's candidate `0.0.2917554` returns 404. Mirror Node historical blocks provide the rates 7, 30 and 60 days earlier. Their appreciation is annualized over actual elapsed time and already includes Stader's reward fee; the research's 6.54% observation is only a labelled fallback.
