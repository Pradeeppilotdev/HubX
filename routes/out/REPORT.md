# HubX DeFi routes

Generated: 2026-12-04T21:13:05.835Z
Input: market-backfill-v2.json

## Overall verdict

TOP_PICK — HBAR/DOVU: Top pick: full range beats staking; too volatile for a tight range

## Ranked routes

| Rank | Route | Strategy | Verdict | Pool liquidity | Stablecoin peg | 30d net APR vs hold | 60d net APR vs hold | V2 managed net proxy APR, 30d | 24h LP flow at backfill end | Reason |
| ---: | --- | --- | --- | ---: | --- | ---: | ---: | ---: | ---: | --- |
| 1 | HBAR/DOVU (V2) | full-range | TOP_PICK | $194,365 | — | 29.50% | 50.67% | -45.78% | 0.06% | Top pick: full range beats staking; too volatile for a tight range |
| 2 | HBARX | — | SUPPLY | — | — | 5.93% | 5.91% | — | — | better staking: 5.93% vs 1.81% native; 24h unstake |
| 3 | HBAR/gib (V2) | full-range | SUPPLY | $89,934 | — | 2.94% | 3.27% | 2.94% | 0.00% | Full-range net yield beats staking with steady fees |
| 4 | SAUCE/HBAR (V2) | managed-range | WAIT | $197,751 | — | 36.01% | 37.25% | 36.01% | 1.77% | Managed-range proxy looks stronger, but its inventory return is unverified |
| 5 | USDC/HBAR (V2) | full-range | WAIT | $2,796,578 | USDC: 0.21% OK | 1.52% | -14.40% | -0.30% | -1.58% | 30-day net yield does not beat the staking benchmark |
| 6 | USDC/USDT0 (V2) | full-range | WAIT | $269,112 | USDC: 0.21% OK; USDT0: 0.13% OK | 1.40% | 1.30% | 1.40% | -19.64% | 30-day net yield does not beat the staking benchmark |
| 7 | SAUCE/HBAR (V1) | full-range | WAIT | $491,134 | — | 1.15% | 0.39% | — | 0.00% | Recent fees are less than half the 30-day pace |
| 8 | HBARX/HBAR (V2) | full-range | WAIT | $4,404,880 | — | 0.34% | 0.41% | 0.34% | -0.15% | Recent fees are less than half the 30-day pace |
| 9 | Bonzo Vaults | PENDING_DATA | WAIT | — | — | — | — | — | — | Unverified returns |
| 10 | ICHI vaults | PENDING_DATA | WAIT | — | — | — | — | — | — | Unverified returns |
| 11 | HBAR | — | WAIT | — | — | — | — | — | — | Native staking is the live network benchmark |
| 12 | xSAUCE | — | WAIT | — | — | — | — | — | — | Estimated xSAUCE return is unverified and has SAUCE price risk |
| 13 | HBAR/BONZO (V2) | full-range | AVOID | $113,412 | — | -5.65% | -2.80% | -9.30% | 0.00% | BONZO is untrusted: top ten non-excluded holders own 78.0425% |
| 14 | Bonzo Lend | — | AVOID | — | — | — | — | — | — | Exploited July 11 2026 in a $9.05 million oracle attack |
| 15 | HLiquity | — | AVOID | — | — | — | — | — | — | Allowance-draining warning; excluded |
| 16 | HBARX looping | — | AVOID | — | — | — | — | — | — | No safe lending market on Hedera |

Backfill window ends: 2026-12-04T00:00:00.000Z.

## Live staking and token trust

Native staking benchmark: **1.81% APR** (LIVE; Best observed eligible-node daily rate, annualized; selected node and future rate may differ).

Stader HBARX: **1.44866155 HBAR/HBARX** now; realized net APR: 7d **5.94%**, 30d **5.93%**, 60d **5.91%**. Exchange-rate growth already reflects Stader's fee.

| Token | Trust | Age, days | Top-ten share | Admin | Wipe | Freeze | Pause | Supply | Reason |
| --- | --- | ---: | ---: | --- | --- | --- | --- | --- | --- |
| HBAR | TRUSTED | 1469 | — | false | false | false | false | true | protocol-controlled mint (wrapper/liquid staking) |
| SAUCE | TRUSTED | 1740 | 49.22% | true | false | false | false | true | No flagged keys or holder concentration above 50% |
| DOVU | TRUSTED | 1186 | 12.88% | false | false | false | false | false | No flagged keys or holder concentration above 50% |
| gib | TRUSTED | 717 | 25.33% | false | false | false | false | true | No flagged keys or holder concentration above 50% |
| BONZO | UNTRUSTED | 658 | 78.04% | false | false | false | false | false | top ten non-excluded holders own 78.0425% |
| HBARX | TRUSTED | 1701 | 40.65% | true | false | false | false | true | protocol-controlled mint (wrapper/liquid staking) |
| USDC | TRUSTED | 1900 | — | true | false | true | false | true | regulated stablecoin, issuer-controlled keys |
| USDT0 | TRUSTED | 290 | — | true | true | true | false | true | regulated stablecoin, issuer-controlled keys |

### Stablecoin issuer key holders

| Token | Key | On-chain holder |
| --- | --- | --- |
| USDC | admin | 2-signature threshold key; SHA-256 2fb6cde978d59b0a548e17a625905b64aa2fc91c7f55c01da4202ccf26ff8021 |
| USDC | freeze | 2-signature threshold key; SHA-256 7ab942d9505e18eb25e158d4f2853da0657893a0309c9fa76b765443689aaf42 |
| USDC | supply | 2-signature threshold key; SHA-256 e61d1ef24853ae053d60271688f1b926637443e400b6a3b54e43c140b18aff75 |
| USDT0 | admin | 0.0.9938995 (verified contract) |
| USDT0 | wipe | 0.0.9938995 (verified contract) |
| USDT0 | freeze | 0.0.9938995 (verified contract) |
| USDT0 | supply | 0.0.10282786 (verified contract) |

Circle USDC threshold keys expose public signer keys, but Mirror Node does not identify the signer account owners. Exact key protobufs are recorded in `routes.json`.

HBAR in LP pools is the WHBAR HTS token `0.0.1456986`; native HBAR staking uses the network reward rate. WHBAR and HBARX mint keys are held by verified deposit-backed protocol contracts. WHBAR, USDC, and USDT0 skip concentration for their wrapper or issuer models. Stablecoin peg deviations use the backfill pool USD price against $1; 0.30% is a warning and 0.50% blocks. Current pool liquidity uses live Mirror Node balances valued at backfill snapshot prices.

## Data gaps

- Native APR is the best observed eligible-node rate; a client staking to another node may earn less.
- Stader historical exchange-rate APR is observed after its fee; future returns remain unknown. Entry is a direct mint and exit is a free 24h unstake; a DEX sale is an optional alternative.
- The supplied V2 backfill has no rewards section; pool rewards came from the live LARI epoch when available.
- LARI is a projected current-epoch allocation; position eligibility, accrued claims, historical rewards and payout are unverified.
- Position size, execution path and V2 depth are missing; price impact and break-even days are PENDING_DATA.
- Exact V2 time in range and concentrated-liquidity inventory P&L are unavailable from swap events; the report includes an observed-swap share and a full-range IL proxy.
- LP flow uses backfill events through the report end and token deltas at snapshot prices; V2 burn and collection accounting may be incomplete.
- Current pool balances use live Mirror Node reads but backfill token prices, so the current dollar valuation can differ from an executable quote.
- Stablecoin depeg checks use the backfill pool snapshot USD prices, not a live executable quote; refresh the backfill to assess a later peg.
- Contract holders below the 0.1% supply scan threshold are not subtracted from the concentration denominator; each reported top-ten account was checked on Mirror Node.
- Vaults and any future pools absent from the supplied backfill still need historical returns, liquidity and trust evidence.

## Sources

- [SaucerSwap current LARI epoch](https://api.saucerswap.finance/v2/rewards)
- [Hedera Mirror Node Stader stake manager](https://mainnet.mirrornode.hedera.com/api/v1/contracts/0.0.1412503)
- [Hedera Mirror Node WHBAR token](https://mainnet.mirrornode.hedera.com/api/v1/tokens/0.0.1456986)
- [Hedera Mirror Node network staking](https://mainnet.mirrornode.hedera.com/api/v1/network/stake)
- [Circle native USDC on Hedera](https://www.circle.com/multi-chain-usdc/hedera)
- [USDT0 Hedera deployments](https://docs.usdt0.to/technical-documentation/deployments)
- [Stader Hedera staking audit](https://www.staderlabs.com/docs/Halborn/StaderLabs_Hedera_Stader_Protocol_v3_Smart_Contract_Security_Audit%20final%20.pdf)
- [DefiLlama Hedera Stader adapter](https://github.com/DefiLlama/dimension-adapters/blob/master/fees/stader.ts)
- [Bonzo published treasury and reward accounts](https://docs.bonzo.finance/hub/transparency/accounts-and-contracts)
- Local input: the supplied market-backfill JSON; route mechanics and static rates: Hedera_Yield_Routes_Research.md.

## Method

LP fees use volume × fee tier × 5/6 ÷ snapshot liquidity. Full-range IL uses the first and last 10 swap-price medians. The V2 managed range starts at ±20%; it recenters when a swap reaches ±16%, charges one pool-tier swap fee on half the position, and earns fees only on observed in-range swaps. Rewards use the current LARI epoch only. No transactions or wallet calls are made.
