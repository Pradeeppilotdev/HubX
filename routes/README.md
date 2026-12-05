# HubX DeFi route engine — agent handoff

This folder scores Hedera yield routes from a 60-day SaucerSwap backfill and read-only mainnet data. It writes one verdict per route in the shared `id`, `lane`, `asset`, `chain`, `label`, `reason`, `readings`, `action`, `ts` shape, plus a ranked Markdown report. It uses no wallet, key, or transaction. The externally supplied `DeFi_Engine_Spec.md` is the rule source; `Hedera_Yield_Routes_Research.md` supplies route mechanics, IDs, and fallback observations.

## Changes

- **Strategy tie-break:** a pool selects full range unless the managed-range net APR beats full range by at least **0.5 percentage points on both the 30-day and 60-day windows**. Otherwise full range is selected; unverified managed-only wins stay `WAIT`, and a full-range pick is judged on the full-range numbers.
- **Staking routes:** an unknown break-even no longer blocks a route with no entry swap. Stader HBARX enters by direct mint (no swap fee or price impact) and exits by a free 24h unstake, with a DEX sale as an optional alternative. When its realized APR beats the native staking benchmark it is `SUPPLY` with reason `better staking: X% vs Y% native; 24h unstake`.

## Run it

From the HubX repository root, with Node.js 22 or later and network access:

```sh
node routes/run.js --input routes/market-backfill.json
node routes/run.js --input routes/market-backfill-v2.json
```

The second command uses the copied V2 file and is the current run. Alternatively, put either backfill in the repository root, `routes/`, or `routes/input/` and run `node routes/run.js`; V2 wins when both exist. An explicit `--input` wins over auto-discovery. Each run overwrites `routes/out/routes.json` and `routes/out/REPORT.md`. The original backfill is ignored by root `.gitignore`; the 124 MB V2 input is ignored by `routes/.gitignore` and stays local. Work on `codex-routes`, pull before editing and before pushing, commit only `/routes`, and stop on merge conflicts.

### Regenerate the 124 MB V2 input

The local backfill builder lives outside this Git repository at `/Users/mac/Documents/Headquarters/hubX/hubx-backfill/scripts/build_backfill_v2.py`. It needs that folder's `market-backfill.json`, `saucerswap_pools.json`, and `scripts/lib_backfill.py`, plus read access to Hedera Mirror Node. It uses Python's standard library and cached contract logs. Its `START`, `END`, and `LAST30` constants are pinned to the current 60-day period; update those constants and the original input for a later window.

```sh
cd /Users/mac/Documents/Headquarters/hubX/hubx-backfill
python3 scripts/build_backfill_v2.py --days 60 --output market-backfill-v2.json --workers 8
cp market-backfill-v2.json /Users/mac/Documents/Headquarters/HubX-repo/routes/market-backfill-v2.json
cd /Users/mac/Documents/Headquarters/HubX-repo
node routes/run.js --input routes/market-backfill-v2.json
```

The builder fetches SaucerSwap V2 pool contract logs through `https://mainnet-public.mirrornode.hedera.com/api/v1/contracts/{contractId}/results/logs`; pool metadata comes from its local `saucerswap_pools.json` snapshot. The current builder does **not** write a `rewards` section; the scorer fetches live LARI separately.

## File and folder map

| Path | Purpose |
| --- | --- |
| `routes/run.js` | CLI input selection, LARI and Stader reads, 30/60-day scoring, verdicts, ranking, output generation. |
| `routes/risk.js` | Mirror Node token trust, smart-contract holder classification, current pool balances, native staking rate. |
| `routes/peg.js` / `routes/peg.test.js` | Stablecoin peg thresholds and boundary checks (`node --test routes/peg.test.js`). |
| `routes/.gitignore` | Keeps the large V2 input and macOS metadata out of commits. |
| `routes/market-backfill.json` | Local ignored base 60-day input; the external V2 builder extends its pools and reports. |
| `routes/market-backfill-v2.json` | Current local ignored input with eight pools, including three added V2 pools. Its supplied version has **no** top-level `rewards` section. |
| `routes/out/routes.json` | Generated machine-readable verdict array. |
| `routes/out/REPORT.md` | Generated ranked routes, top pick or pending decision, trust, rates, and gaps. |

## Data sources and endpoints

| Source | Endpoint or file | Code |
| --- | --- | --- |
| Swaps, LP mint/burn events, snapshot token prices, 30/60-day volumes | Supplied backfill JSON | `run.js:args`, `poolWindow`, `flow`, `poolRoute` |
| Current pool token balances and TVL at snapshot token prices | Hedera Mirror Node `/tokens/{tokenId}/balances?account.id={poolId}` | `risk.js:poolLiquidities`, `run.js:poolRoute` |
| Current LARI epoch and pool allocations | `https://api.saucerswap.finance/v2/rewards` | `run.js:liveRewards`, `rewardForPool` |
| Optional V2 reward overrides | Backfill `rewards` section | `run.js:rewardFromInput` |
| HTS keys, supply type, treasury, creation time | `https://mainnet.mirrornode.hedera.com/api/v1/tokens/{tokenId}` | `risk.js:tokenRisks` |
| Holder balances and current pool token balances | `/api/v1/tokens/{tokenId}/balances` | `risk.js:largeHolders`, `concentration`, `poolLiquidities` |
| Smart-contract identity | `/api/v1/contracts/{accountId}` | `risk.js:isContract` |
| Native staking network maximum and eligible-node rate | `/api/v1/network/stake`, `/api/v1/network/nodes` | `risk.js:nativeStakingRate` |
| Stader current/historical exchange rates | `/api/v1/contracts/0.0.1412503`, `/api/v1/contracts/call`, `/api/v1/blocks` | `run.js:staderRate` |
| Stablecoin issuer identity | `https://www.circle.com/multi-chain-usdc/hedera`, `https://docs.usdt0.to/technical-documentation/deployments` | `risk.js:stablecoinIssuers` |
| Stablecoin pool snapshot USD prices | Backfill `tokenA.priceUsd` / `tokenB.priceUsd`, sourced from SaucerSwap pool metadata | `peg.js:pegReading`, `run.js:poolRoute` |
| Bonzo treasury and staking-reward account identities | `https://docs.bonzo.finance/hub/transparency/accounts-and-contracts` | `risk.js:bonzoExcluded` |
| Stader contract and fee provenance | `https://github.com/DefiLlama/dimension-adapters/blob/master/fees/stader.ts` and the Stader audit linked in `routes/out/REPORT.md` | `run.js:STADER_CONTRACT`, `staderRate` |

The backfill labels WHBAR HTS token `0.0.1456986` as `HBAR` in LP pools; native HBAR staking is separate. Stader HBARX is token `0.0.834116`, and its verified manager is contract `0.0.1412503`. `getExchangeRate()` selector `0xe6aa216c` has scale `1e8`, checked using `decimals()` selector `0x313ce567`. Historical 7/30/60-day block calls provide annualized exchange-rate growth already after Stader's 10% reward fee. The research's 6.54% Stader rate and spec's 3.2% native rate are labelled fallbacks only. xSAUCE's 3.2% remains an unverified research estimate.

## Scoring rules and thresholds

| Rule | Location |
| --- | --- |
| Swap price = `abs(deltaB / 10^decB) / abs(deltaA / 10^decA)`; first/last ten price medians | `run.js:swapPrice`, `median`, `poolWindow` |
| Full-range IL = `2√k / (1+k) − 1`, where `k=end/start` | `run.js:poolWindow` |
| Fee yield = volume × fee tier × `5/6` ÷ live pool-balance TVL at backfill token prices; annualize × `365/days` | `run.js:poolWindow`, `poolRoute` |
| Current LARI epoch rewards are annualized; a pool absent from a successfully fetched epoch gets **zero**, while a failed fetch is `UNVERIFIED` | `run.js:liveRewards`, `rewardForPool` (`LIVE_ZERO`) |
| Input reward allocation in USD and epoch duration override live LARI when present; an APR alone is `PENDING_DATA` because it cannot be recalculated against live TVL | `run.js:rewardFromInput`, `poolRoute` |
| 30/60-day full-range net versus hold = fees + projected rewards + IL; net APR versus staking subtracts live native APR | `run.js:poolWindow`; `BENCHMARK_APR` set in `main` from `risk.js:nativeStakingRate` |
| V2 managed range ±20%; recenter at ±16%; cost one pool-tier fee on half the position; earn fees only on in-range observed swap volume | `run.js:managed`, `poolWindow` |
| Select full range unless the managed-range net APR beats it by at least **0.5 percentage points on both the 30-day and 60-day windows**; V1 uses full range | `run.js:poolRoute` strategy block |
| Recent 7-day fee pace must be at least **50%** of 30-day weekly pace | `run.js:poolRoute` `trendRatio >= 0.5` |
| LP flow = signed mint/burn deltas at snapshot prices over 24h/7d before backfill end, divided by live pool-balance TVL | `run.js:flow`, `poolRoute` |
| USDC and USDT0 depeg = absolute difference between backfill pool USD price and $1; **0.30%** warns, **0.50%** blocks | `peg.js:STABLECOIN_IDS`, `PEG_WARNING_PCT`, `PEG_BLOCK_PCT`, `pegReading`; `run.js:poolRoute` |
| AVOID when a token is untrusted, stablecoin depeg reaches 0.50%, current pool balances valued at snapshot prices are below **$50,000**, 24h LP outflow exceeds **25%**, or 30-day net versus hold is negative | `run.js:poolRoute` verdict chain |
| SUPPLY when trusted, live liquidity is known and above floor, full-range 30-day APR beats native staking, and fee pace passes 50% | `run.js:poolRoute` verdict chain |
| TOP_PICK is highest 30-day net APR among SUPPLY; STAY_PUT only with complete required pool data and no qualifier; else WAIT | `run.js:main` selection block |
| Native APR = best eligible-node daily tinybar reward per HBAR × `365 / 1e8 × 100`; 3.2% fallback is `UNVERIFIED` | `risk.js:nativeStakingRate` |
| Break-even = `365 × round-trip cost / (strategy APR − benchmark APR)`; days stay `PENDING_DATA` without size, hops, network cost and executable price impact | `run.js:poolRoute` `breakEven` |

The spec also lists health warnings/blocks for swap price impact (0.30%/1.00%), HBARX redemption deviation (0.50%/2.00%), position size/TVL (1%/5%), liquidity decline (10% warning/25% block), and reward APR drop (20% warning/re-evaluate). Stablecoin depeg and the 25% liquidity-flow block are implemented. The other thresholds currently live only in `DeFi_Engine_Spec.md`; executable quote, size, or historical reward data is needed before applying them without guessing.

## Token trust

`risk.js:tokenRisks` reads HTS admin, wipe, freeze, pause, and supply keys, supply type, age, and balances for each pool token. It records each key. A wipe/freeze/pause key, plain-account or multisig unlimited-mint supply key, or top-ten non-contract holder share above **50%** makes a token `UNTRUSTED`. An unknown unlimited-mint contract key is flagged until its protocol is verified. Missing evidence makes only that token `UNRESOLVED`; pools containing it cannot receive SUPPLY. Token age is recorded, with no invented age threshold.

**Protocol-controlled mint exception:** `risk.js:supplyKeyHolder` decodes the Mirror Node protobuf key. `risk.js:protocolMintContracts` recognizes only WHBAR `0.0.1456986` → wrapper contract `0.0.1456985` and HBARX `0.0.834116` → Stader contract `0.0.1412503`. `isContract` confirms each key holder is an actual mainnet contract. For these deposit-backed mint keys, infinite supply is not a rug flag. The output records `supplyKeyHolder`, `protocolControlledMint: true`, and, absent other flags, reason `protocol-controlled mint (wrapper/liquid staking)`. WHBAR concentration is skipped because it is 1:1 backed by HBAR.

**Issuer-controlled stablecoin exception:** `risk.js:stablecoinIssuers` recognizes only Circle native USDC `0.0.456858` and USDT0 `0.0.10282787`, with issuer sources above. Their supply, freeze, and wipe keys are expected issuer controls and are not rug flags. Their holder concentration is skipped. If the token identity and age resolve, the token is `TRUSTED` with reason `regulated stablecoin, issuer-controlled keys`. `keyHolders` records every available HTS key's decoded contract ID or exact public threshold-key protobuf and hash; a public threshold key does not reveal signer account IDs. The separate `readings.depeg` gate checks the pool snapshot price against $1, warning at 0.30% and blocking at 0.50%. A missing price keeps only the affected pool at WAIT.

For other tokens, `risk.js:largeHolders` scans holders above **0.1% of supply**, checking each candidate with `/contracts/{accountId}`. All identified smart contracts are excluded from the top ten, along with documented pool, treasury, and staking accounts, including Bonzo's published accounts. `concentration` subtracts their balances from the denominator and records the included top ten and excluded accounts. Contracts below the scan threshold remain a denominator limitation, disclosed in the output.

## Route coverage and verdicts

`run.js:main` emits native staking, Stader HBARX, every input LP pool, xSAUCE, HBAR/USDC V2, HBAR/SAUCE V2, USDC/USDT0 V2, ICHI vaults, Bonzo Vaults, Bonzo Lend, HLiquity, and HBARX looping. The current V2 file adds `0.0.3964804` (USDC/HBAR), `0.0.10418141` (USDC/USDT0), and `0.0.3951117` (SAUCE/HBAR V2). Missing pools and vault returns are WAIT. Bonzo Lend, HLiquity and looping are policy AVOID entries from the spec. Each pool's `readings.strategy.selected` says `full-range` or `managed-range`; each verdict has a one-line plain-English reason. The current V2 run ranks SAUCE/HBAR full range as TOP_PICK. Reruns can change these results.

## Known gaps and limitations

- Backfill LP flow ends at the report timestamp, not the current moment. V2 burn/collection accounting may make its 24h/7d flow estimates incomplete.
- Pool balances are live, but their dollar values use backfill prices. Fee and reward yields use this live-balance TVL; the REST-derived backfill TVL is retained only as `backfillLiquidityUsd` for comparison. They are estimates, not executable quotes.
- Stablecoin depeg checks use the backfill pool snapshot USD prices, not a live executable quote. Refresh the input to test a later peg.
- Current-epoch LARI rewards are projected across historical 30/60-day windows; past accrual, eligibility and payout are unverified. A successful epoch with no pool row is zero; a failed fetch is unverified.
- Exact V2 time in range and concentrated-liquidity inventory P&L cannot be reconstructed from swaps. Managed results report observed-swap share and use full-range IL as an explicitly labelled proxy.
- Top-ten candidates are checked against Mirror Node contracts. Contract balances below the 0.1% supply scan threshold remain in the denominator; borderline concentration needs a fuller crawl.
- Position size, execution path, V2 depth, price impact and network fees are unavailable; break-even days and several health gates remain `PENDING_DATA`. Stader HBARX uses a direct mint and a free 24h unstake, so its unknown break-even does not block a `SUPPLY` verdict.
- The supplied V2 data has all three added pools but no `rewards` section despite the handoff description; the current run uses the live LARI epoch. Vault evidence is still absent. The scorer accepts a future input reward section automatically.
- TOP_PICK currently ranks by 30-day APR. The spec's qualitative bonus for steady LP inflow has no numeric weight and is not invented here.

## Next steps

1. Obtain a verified per-pool `rewards` section or historical LARI accruals if the teammate intended to include them in V2; compare them with live epoch allocations before changing verdicts.
2. Add current prices, executable quote depth, position size, and entry/exit paths for price-impact gates and break-even days.
3. Add a live trailing LP-event window and verified historical LARI accruals, retaining the backfill endpoint for reproducibility.
4. Obtain V2 position inventory and elapsed time in range to replace the managed IL proxy.
5. Extend contract-holder scanning below the threshold for tokens near 50%, and maintain the protocol mint allowlist as contracts change.
