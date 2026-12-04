# HubX DeFi routes

Generated: 2026-12-04T20:15:56.571Z
Input: market-backfill.json

## Overall verdict

TOP_PICK — HBAR/DOVU: Top pick: full range beats staking; too volatile for a tight range

## Ranked routes

| Rank | Route | Strategy | Verdict | Pool liquidity | 30d net APR vs hold | 60d net APR vs hold | V2 managed net proxy APR, 30d | 24h LP flow at backfill end | Reason |
| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | HBAR/DOVU | full-range | TOP_PICK | $200,617 | 29.50% | 50.67% | -45.78% | 0.06% | Top pick: full range beats staking; too volatile for a tight range |
| 2 | HBAR/gib | full-range | SUPPLY | $89,934 | 2.94% | 3.27% | 2.94% | 0.00% | Full-range net yield beats staking with steady fees |
| 3 | SAUCE/HBAR | full-range | WAIT | $491,126 | 1.15% | 0.39% | — | 0.00% | Recent fees are less than half the 30-day pace |
| 4 | HBARX/HBAR | full-range | WAIT | $4,404,826 | 0.34% | 0.41% | 0.34% | -0.15% | Recent fees are less than half the 30-day pace |
| 5 | Bonzo Vaults | PENDING_DATA | WAIT | — | — | — | — | — | Unverified returns |
| 6 | HBAR/SAUCE | PENDING_DATA | WAIT | — | — | — | — | — | Pool backfill is missing |
| 7 | HBAR/USDC | PENDING_DATA | WAIT | — | — | — | — | — | Pool backfill is missing |
| 8 | ICHI vaults | PENDING_DATA | WAIT | — | — | — | — | — | Unverified returns |
| 9 | HBAR | — | WAIT | — | — | — | — | — | Native staking is the live network benchmark |
| 10 | HBARX | — | WAIT | — | — | — | — | — | HBARX exit costs remain unresolved |
| 11 | USDC/USDT0 | PENDING_DATA | WAIT | — | — | — | — | — | Pool backfill is missing |
| 12 | xSAUCE | — | WAIT | — | — | — | — | — | Estimated xSAUCE return is unverified and has SAUCE price risk |
| 13 | HBAR/BONZO | full-range | AVOID | $113,369 | -5.65% | -2.80% | -9.30% | 0.00% | BONZO is untrusted: top ten non-excluded holders own 78.1092% |
| 14 | Bonzo Lend | — | AVOID | — | — | — | — | — | Exploited July 11 2026 in a $9.05 million oracle attack |
| 15 | HLiquity | — | AVOID | — | — | — | — | — | Allowance-draining warning; excluded |
| 16 | HBARX looping | — | AVOID | — | — | — | — | — | No safe lending market on Hedera |

Backfill window ends: 2026-12-04T00:00:00.000Z.

## Live staking and token trust

Native staking benchmark: **1.81% APR** (LIVE; Best observed eligible-node daily rate, annualized; selected node and future rate may differ).

Stader HBARX: **1.44866155 HBAR/HBARX** now; realized net APR: 7d **5.94%**, 30d **5.93%**, 60d **5.91%**. Exchange-rate growth already reflects Stader's fee.

| Token | Trust | Age, days | Top-ten share | Admin | Wipe | Freeze | Pause | Supply | Reason |
| --- | --- | ---: | ---: | --- | --- | --- | --- | --- | --- |
| HBAR | TRUSTED | 1469 | — | false | false | false | false | true | protocol-controlled mint (wrapper/liquid staking) |
| SAUCE | TRUSTED | 1740 | 49.23% | true | false | false | false | true | No flagged keys or holder concentration above 50% |
| DOVU | TRUSTED | 1186 | 12.44% | false | false | false | false | false | No flagged keys or holder concentration above 50% |
| gib | TRUSTED | 717 | 25.34% | false | false | false | false | true | No flagged keys or holder concentration above 50% |
| BONZO | UNTRUSTED | 658 | 78.11% | false | false | false | false | false | top ten non-excluded holders own 78.1092% |
| HBARX | TRUSTED | 1701 | 40.65% | true | false | false | false | true | protocol-controlled mint (wrapper/liquid staking) |

HBAR in LP pools is the WHBAR HTS token `0.0.1456986`; native HBAR staking uses the network reward rate. WHBAR and HBARX mint keys are held by verified deposit-backed protocol contracts. WHBAR concentration is skipped because it is 1:1 backed. Current pool liquidity uses live Mirror Node balances valued at backfill snapshot prices.

## Data gaps

- Native APR is the best observed eligible-node rate; a client staking to another node may earn less.
- Stader historical exchange-rate APR is observed after its fee; future returns and redemption costs remain unknown.
- LARI is a projected current-epoch allocation; position eligibility, accrued claims, historical rewards and payout are unverified.
- Position size, execution path and V2 depth are missing; price impact and break-even days are PENDING_DATA.
- Exact V2 time in range and concentrated-liquidity inventory P&L are unavailable from swap events; the report includes an observed-swap share and a full-range IL proxy.
- LP flow uses backfill events through the report end and token deltas at snapshot prices; V2 burn and collection accounting may be incomplete.
- Current pool balances use live Mirror Node reads but backfill token prices, so the current dollar valuation can differ from an executable quote.
- Contract holders below the 0.1% supply scan threshold are not subtracted from the concentration denominator; each reported top-ten account was checked on Mirror Node.
- Pools absent from the supplied backfill still need historical swaps, liquidity and token trust evidence.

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
