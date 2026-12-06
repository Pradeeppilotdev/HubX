# HubX DeFi routes

Generated: 2026-12-06T08:14:19.887Z
Input: market-backfill-v2.json

## Overall verdict

TOP_PICK — SAUCE/HBAR: Top pick: full range beats staking; too volatile for a tight range

## Ranked routes

| Rank | Route | Strategy | Verdict | Pool liquidity | Stablecoin peg | 30d net APR vs hold | 60d net APR vs hold | V2 managed net proxy APR, 30d | 24h LP flow at backfill end | Reason |
| ---: | --- | --- | --- | ---: | --- | ---: | ---: | ---: | ---: | --- |
| 1 | SAUCE/HBAR (V2) | full-range | TOP_PICK | $198,919 | — | 34.48% | 35.88% | 32.66% | 0.94% | Top pick: full range beats staking; too volatile for a tight range |
| 2 | HBAR/DOVU (V2) | full-range | SUPPLY | $195,741 | — | 18.74% | 41.95% | -92.99% | 0.71% | Full range beats staking; too volatile for a tight range |
| 3 | HBARX | — | SUPPLY | — | — | 5.94% | 5.92% | — | — | better staking: 5.94% vs 1.81% native; 24h unstake |
| 4 | USDC/HBAR (V2) | full-range | SUPPLY | $2,790,949 | USDC: 0.21% OK | 2.80% | -8.37% | -0.85% | -0.76% | Full range beats staking; too volatile for a tight range |
| 5 | USDC/USDT0 (V2) | full-range | WAIT | $269,140 | USDC: 0.21% OK; USDT0: 0.13% OK | 1.48% | 1.34% | 1.48% | 0.00% | 30-day net yield does not beat the staking benchmark |
| 6 | HBARX/HBAR (V2) | full-range | WAIT | $4,401,227 | — | 0.34% | 0.38% | 0.34% | -0.08% | 30-day net yield does not beat the staking benchmark |
| 7 | HBAR/gib (V2) | full-range | WAIT | $90,116 | — | 0.21% | 3.19% | -5.88% | 0.00% | 30-day net yield does not beat the staking benchmark |
| 8 | Bonzo Vaults | PENDING_DATA | WAIT | — | — | — | — | — | — | Unverified returns |
| 9 | ICHI vaults | PENDING_DATA | WAIT | — | — | — | — | — | — | Unverified returns |
| 10 | HBAR | — | WAIT | — | — | — | — | — | — | Native staking is the live network benchmark |
| 11 | xSAUCE | — | WAIT | — | — | — | — | — | — | Estimated xSAUCE return is unverified and has SAUCE price risk |
| 12 | SAUCE/HBAR (V1) | full-range | AVOID | $491,414 | — | -0.06% | 0.29% | — | 0.00% | 30-day net return versus holding the tokens is negative |
| 13 | HBAR/BONZO (V2) | full-range | AVOID | $113,406 | — | -5.45% | -5.43% | -9.10% | 0.00% | BONZO is untrusted: top ten non-excluded holders own 78.1793% |
| 14 | Bonzo Lend | — | AVOID | — | — | — | — | — | — | Exploited July 11 2026 in a $9.05 million oracle attack |
| 15 | HLiquity | — | AVOID | — | — | — | — | — | — | Allowance-draining warning; excluded |
| 16 | HBARX looping | — | AVOID | — | — | — | — | — | — | No safe lending market on Hedera |

Backfill window ends: 2026-12-06T08:14:13.000Z.

## Live staking and token trust

Native staking benchmark: **1.81% APR** (LIVE; Best observed eligible-node daily rate, annualized; selected node and future rate may differ).

Stader HBARX: **1.44913738 HBAR/HBARX** now; realized net APR: 7d **5.95%**, 30d **5.94%**, 60d **5.92%**. Exchange-rate growth already reflects Stader's fee.

| Token | Trust | Age, days | Top-ten share | Admin | Wipe | Freeze | Pause | Supply | Reason |
| --- | --- | ---: | ---: | --- | --- | --- | --- | --- | --- |
| HBAR | TRUSTED | 1470 | — | false | false | false | false | true | protocol-controlled mint (wrapper/liquid staking) |
| SAUCE | TRUSTED | 1741 | 48.35% | true | false | false | false | true | No flagged keys or holder concentration above 50% |
| DOVU | TRUSTED | 1187 | 12.89% | false | false | false | false | false | No flagged keys or holder concentration above 50% |
| gib | TRUSTED | 719 | 24.92% | false | false | false | false | true | No flagged keys or holder concentration above 50% |
| BONZO | UNTRUSTED | 659 | 78.18% | false | false | false | false | false | top ten non-excluded holders own 78.1793% |
| HBARX | TRUSTED | 1703 | 40.89% | true | false | false | false | true | protocol-controlled mint (wrapper/liquid staking) |
| USDC | TRUSTED | 1902 | — | true | false | true | false | true | regulated stablecoin, issuer-controlled keys |
| USDT0 | TRUSTED | 292 | — | true | true | true | false | true | regulated stablecoin, issuer-controlled keys |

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

LP fees and LARI APR use live Mirror Node pool balances valued at backfill snapshot prices as the TVL denominator; the REST-derived backfill liquidity is shown for comparison only. Full-range IL uses the first and last 10 swap-price medians. The V2 managed range starts at ±20%; it recenters when a swap reaches ±16%, charges one pool-tier swap fee on half the position, and earns fees only on observed in-range swaps. Rewards use the current LARI epoch only. No transactions or wallet calls are made.


## Actions (what to actually do)

HubX never executes or signs anything; these are instructions plus read-only quotes. Actions refresh hourly with the verdicts.
1. **SAUCE/HBAR** (TOP_PICK) — SaucerSwap V2 full-range supply: ~$501.56 SAUCE + ~$498.44 HBAR per $1,000; <=$19,891.89; quote HBAR -> SAUCE OK
2. **HBAR/DOVU** (SUPPLY) — SaucerSwap V2 full-range supply: ~$467.74 HBAR + ~$532.26 DOVU per $1,000; <=$19,574.1; quote HBAR -> DOVU OK
3. **HBARX** (SUPPLY) — Stader 0.0.1412503: stake HBAR for HBARX at 1.44913738 HBAR/HBARX; free 24h unstake; 5.93829% 30d net APR vs hold
4. **USDC/HBAR** (SUPPLY) — SaucerSwap V2 full-range supply: ~$505.07 USDC + ~$494.93 HBAR per $1,000; <=$279,094.93; quote HBAR -> USDC FAILED (Invalid request)
5. **USDC/USDT0** (WAIT) — WATCH: 30d net APR vs hold rises above the staking benchmark (1.814415%). Trigger: 30d net APR vs hold > 1.814415% (currently 1.480855%).
6. **HBARX/HBAR** (WAIT) — WATCH: 30d net APR vs hold rises above the staking benchmark (1.814415%). Trigger: 30d net APR vs hold > 1.814415% (currently 0.337704%).
7. **HBAR/gib** (WAIT) — WATCH: 30d net APR vs hold rises above the staking benchmark (1.814415%). Trigger: 30d net APR vs hold > 1.814415% (currently 0.206022%).
8. **Bonzo Vaults** (WAIT) — WATCH: Returns/liquidity/trust evidence gets verified. Trigger: verified 30d net return above the staking benchmark with trusted tokens.
9. **ICHI vaults** (WAIT) — WATCH: Returns/liquidity/trust evidence gets verified. Trigger: verified 30d net return above the staking benchmark with trusted tokens.
10. **HBAR** (WAIT) — WATCH: A pool or HBARX route clears the native benchmark. Trigger: route 30d net APR vs hold > 1.814415% (current native).
11. **xSAUCE** (WAIT) — WATCH: Estimated xSAUCE return is unverified and has SAUCE price risk. Trigger: verdict flips to SUPPLY/TOP_PICK on the next hourly refresh.
12. **SAUCE/HBAR** (AVOID) — AVOID — do not enter. If holding: reduce. Why: 30-day net return versus holding the tokens is negative.
13. **HBAR/BONZO** (AVOID) — AVOID — do not enter. If holding: withdraw. Why: BONZO is untrusted: top ten non-excluded holders own 78.1793%.
14. **Bonzo Lend** (AVOID) — AVOID — do not enter. If holding: withdraw. Why: Exploited July 11 2026 in a $9.05 million oracle attack.
15. **HLiquity** (AVOID) — AVOID — do not enter. If holding: reduce. Why: Allowance-draining warning; excluded.
16. **HBARX looping** (AVOID) — AVOID — do not enter. If holding: reduce. Why: No safe lending market on Hedera.

Full per-route action objects (venue, tokens, range/ticks, $1,000 deposit split, steps, read-only swap quote, max deposit, expected 30d/60d, exit condition, risk note) are in `routes.json` under each route’s `action` field.
