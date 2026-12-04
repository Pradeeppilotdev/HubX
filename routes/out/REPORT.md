# HubX DeFi routes

Generated: 2026-12-04T19:47:15.681Z
Input: market-backfill.json

## Overall verdict

WAIT — No route qualifies yet; some market evidence remains unresolved.

## Ranked routes

| Rank | Route | Strategy | Verdict | Pool liquidity | 30d net APR vs hold | 60d net APR vs hold | V2 managed net proxy APR, 30d | 24h LP flow at backfill end | Reason |
| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | Bonzo Vaults | PENDING_DATA | WAIT | — | — | — | — | — | Unverified returns |
| 2 | HBAR/SAUCE | PENDING_DATA | WAIT | — | — | — | — | — | Pool backfill is missing |
| 3 | HBAR/USDC | PENDING_DATA | WAIT | — | — | — | — | — | Pool backfill is missing |
| 4 | ICHI vaults | PENDING_DATA | WAIT | — | — | — | — | — | Unverified returns |
| 5 | HBAR | — | WAIT | — | — | — | — | — | No route qualifies yet; some market evidence remains unresolved |
| 6 | USDC/USDT0 | PENDING_DATA | WAIT | — | — | — | — | — | Pool backfill is missing |
| 7 | xSAUCE | — | WAIT | — | — | — | — | — | Estimated xSAUCE return is unverified and has SAUCE price risk |
| 8 | HBAR/DOVU | full-range | AVOID | $201,106 | 29.50% | 50.67% | -45.78% | 0.06% | HBAR is untrusted: supply key permits unlimited minting; top ten non-excluded holders own 82.9413% |
| 9 | HBARX/HBAR | full-range | AVOID | $4,404,825 | 0.34% | 0.41% | 0.34% | -0.15% | HBARX is untrusted: supply key permits unlimited minting; HBAR is untrusted: supply key permits unlimited minting; top ten non-excluded holders own 82.9413% |
| 10 | HBAR/BONZO | full-range | AVOID | $113,366 | -5.65% | -2.80% | -9.30% | 0.00% | HBAR is untrusted: supply key permits unlimited minting; top ten non-excluded holders own 82.9413%; BONZO is untrusted: top ten non-excluded holders own 81.7208% |
| 11 | Bonzo Lend | — | AVOID | — | — | — | — | — | Exploited July 11 2026 in a $9.05 million oracle attack |
| 12 | HLiquity | — | AVOID | — | — | — | — | — | Allowance-draining warning; excluded |
| 13 | HBARX looping | — | AVOID | — | — | — | — | — | No safe lending market on Hedera |
| 14 | SAUCE/HBAR | full-range | AVOID | $491,124 | — | — | — | 0.00% | HBAR is untrusted: supply key permits unlimited minting; top ten non-excluded holders own 82.9413% |
| 15 | HBAR/gib | full-range | AVOID | $89,934 | — | — | — | 0.00% | HBAR is untrusted: supply key permits unlimited minting; top ten non-excluded holders own 82.9413% |
| 16 | HBARX | — | AVOID | — | — | — | — | — | HBARX is untrusted: supply key permits unlimited minting |

Backfill window ends: 2026-12-04T00:00:00.000Z.

## Live staking and token trust

Native staking benchmark: **1.81% APR** (LIVE; Best observed eligible-node daily rate, annualized; selected node and future rate may differ).

Stader HBARX: **1.44866155 HBAR/HBARX** now; realized net APR: 7d **5.94%**, 30d **5.93%**, 60d **5.91%**. Exchange-rate growth already reflects Stader's fee.

| Token | Trust | Age, days | Top-ten share | Admin | Wipe | Freeze | Pause | Supply | Reason |
| --- | --- | ---: | ---: | --- | --- | --- | --- | --- | --- |
| HBAR | UNTRUSTED | 1469 | 82.94% | false | false | false | false | true | supply key permits unlimited minting; top ten non-excluded holders own 82.9413% |
| SAUCE | TRUSTED | 1740 | 46.84% | true | false | false | false | true | No flagged keys or holder concentration above 50% |
| DOVU | TRUSTED | 1186 | 12.34% | false | false | false | false | false | No flagged keys or holder concentration above 50% |
| gib | TRUSTED | 717 | 26.27% | false | false | false | false | true | No flagged keys or holder concentration above 50% |
| BONZO | UNTRUSTED | 658 | 81.72% | false | false | false | false | false | top ten non-excluded holders own 81.7208% |
| HBARX | UNTRUSTED | 1701 | 43.28% | true | false | false | false | true | supply key permits unlimited minting |

HBAR in LP pools is the WHBAR HTS token `0.0.1456986`; native HBAR staking uses the network reward rate. Current pool liquidity uses live Mirror Node balances valued at backfill snapshot prices. An infinite supply key is flagged under the requested rule even when assigned to a wrapper or staking contract.

## Data gaps

- Native APR is the best observed eligible-node rate; a client staking to another node may earn less.
- Stader historical exchange-rate APR is observed after its fee; future returns and redemption costs remain unknown.
- LARI is a projected current-epoch allocation; position eligibility, accrued claims, historical rewards and payout are unverified.
- Position size, execution path and V2 depth are missing; price impact and break-even days are PENDING_DATA.
- Exact V2 time in range and concentrated-liquidity inventory P&L are unavailable from swap events; the report includes an observed-swap share and a full-range IL proxy.
- LP flow uses backfill events through the report end and token deltas at snapshot prices; V2 burn and collection accounting may be incomplete.
- Current pool balances use live Mirror Node reads but backfill token prices, so the current dollar valuation can differ from an executable quote.
- Pools absent from the supplied backfill still need historical swaps, liquidity and token trust evidence.
- SAUCE/HBAR: No current epoch allocation for this pool.
- HBAR/gib: No current epoch allocation for this pool.

## Sources

- [SaucerSwap current LARI epoch](https://api.saucerswap.finance/v2/rewards)
- [Hedera Mirror Node Stader stake manager](https://mainnet.mirrornode.hedera.com/api/v1/contracts/0.0.1412503)
- [Hedera Mirror Node WHBAR token](https://mainnet.mirrornode.hedera.com/api/v1/tokens/0.0.1456986)
- [Hedera Mirror Node network staking](https://mainnet.mirrornode.hedera.com/api/v1/network/stake)
- [Stader Hedera staking audit](https://www.staderlabs.com/docs/Halborn/StaderLabs_Hedera_Stader_Protocol_v3_Smart_Contract_Security_Audit%20final%20.pdf)
- [DefiLlama Hedera Stader adapter](https://github.com/DefiLlama/dimension-adapters/blob/master/fees/stader.ts)
- [Bonzo published treasury and reward accounts](https://docs.bonzo.finance/hub/transparency/accounts-and-contracts)
- Local input: the supplied market-backfill JSON; route mechanics and static rates: Hedera_Yield_Routes_Research.md.

## Method

LP fees use volume × fee tier × 5/6 ÷ snapshot liquidity. Full-range IL uses the first and last 10 swap-price medians. The V2 managed range starts at ±20%; it recenters when a swap reaches ±16%, charges one pool-tier swap fee on half the position, and earns fees only on observed in-range swaps. Rewards use the current LARI epoch only. No transactions or wallet calls are made.
