# HubX DeFi routes

Generated: 2026-12-04T19:09:49.031Z
Input: market-backfill.json

## Overall verdict

STAY_PUT — Nothing beats native staking right now. No alternative clears the available-data gates.

## Ranked routes

| Rank | Route | Verdict | 30d net APR vs hold | 60d net APR vs hold | V2 managed net proxy APR, 30d | Break-even days | Reason |
| ---: | --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | HBAR | STAY_PUT | — | — | — | — | Nothing beats native staking right now |
| 2 | HBAR/DOVU | WAIT | 29.50% | 50.67% | -45.78% | — | Token trust flags are missing, so this pool cannot be recommended |
| 3 | HBARX/HBAR | WAIT | 0.34% | 0.41% | 0.34% | — | Token trust flags are missing, so this pool cannot be recommended |
| 4 | Bonzo Vaults | WAIT | — | — | — | — | Unverified returns |
| 5 | HBAR/SAUCE | WAIT | — | — | — | — | Pool backfill is missing |
| 6 | HBAR/USDC | WAIT | — | — | — | — | Pool backfill is missing |
| 7 | ICHI vaults | WAIT | — | — | — | — | Unverified returns |
| 8 | SAUCE/HBAR | WAIT | — | — | — | — | Token trust flags are missing, so this pool cannot be recommended |
| 9 | HBAR/gib | WAIT | — | — | — | — | Token trust flags are missing, so this pool cannot be recommended |
| 10 | HBARX | WAIT | — | — | — | — | HBARX realized yield is unverified |
| 11 | USDC/USDT0 | WAIT | — | — | — | — | Pool backfill is missing |
| 12 | xSAUCE | WAIT | — | — | — | — | Estimated xSAUCE return is unverified and has SAUCE price risk |
| 13 | HBAR/BONZO | AVOID | -5.65% | -2.80% | -9.30% | — | 30-day net return versus holding the tokens is negative |
| 14 | Bonzo Lend | AVOID | — | — | — | — | Exploited July 11 2026 in a $9.05 million oracle attack |
| 15 | HLiquity | AVOID | — | — | — | — | Allowance-draining warning; excluded |
| 16 | HBARX looping | AVOID | — | — | — | — | No safe lending market on Hedera |

## Data gaps

- Native staking 3.2% APR is a spec constant, not a verified live rate.
- Stader exchange rate is live at 1.44866155 HBAR/HBARX; a single rate cannot establish 7d or 30d realized APR, so 6.54% remains an unverified fallback.
- LARI is a projected current-epoch allocation; position eligibility, accrued claims, historical rewards and payout are unverified.
- The backfill has no token trust flags, so LP pools cannot receive SUPPLY or TOP_PICK.
- Position size, execution path and V2 depth are missing; price impact and break-even days are PENDING_DATA.
- Exact V2 time in range and concentrated-liquidity inventory P&L are unavailable from swap events; the report includes an observed-swap share and a full-range IL proxy.
- LP flow uses token deltas at snapshot prices; V2 burn and collection accounting may be incomplete.
- HBAR/USDC V2, HBAR/SAUCE V2, and USDC/USDT0 V2 need their pool backfill if absent.
- SAUCE/HBAR: No current epoch allocation for this pool.
- HBAR/gib: No current epoch allocation for this pool.

## Sources

- [SaucerSwap current LARI epoch](https://api.saucerswap.finance/v2/rewards)
- [Hedera Mirror Node Stader stake manager](https://mainnet.mirrornode.hedera.com/api/v1/contracts/0.0.1412503)
- [Stader Hedera staking audit](https://www.staderlabs.com/docs/Halborn/StaderLabs_Hedera_Stader_Protocol_v3_Smart_Contract_Security_Audit%20final%20.pdf)
- [DefiLlama Hedera Stader adapter](https://github.com/DefiLlama/dimension-adapters/blob/master/fees/stader.ts)
- Local input: the supplied market-backfill JSON; route mechanics and static rates: Hedera_Yield_Routes_Research.md.

## Method

LP fees use volume × fee tier × 5/6 ÷ snapshot liquidity. Full-range IL uses the first and last 10 swap-price medians. The V2 managed range starts at ±20%; it recenters when a swap reaches ±16%, charges one pool-tier swap fee on half the position, and earns fees only on observed in-range swaps. Rewards use the current LARI epoch only. No transactions or wallet calls are made.
