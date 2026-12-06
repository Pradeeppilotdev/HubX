# meme-hedera — Hedera token + memecoin data parser

Built 2026-12-04. Read-only. Everything lives in `~/hubx/meme-hedera/` on this VPS only. Run book for the next agent: `README.md`.

## What is running

- **tmux session `meme-hedera`** running `poller.py` (Python 3.12, local `.venv/`, deps: requests, eth_hash).
- Loop: every **120 s** —
  1. Pull SaucerSwap REST: `/tokens` (prices/decimals), `/pools` (V1), `/v2/pools` (V2).
  2. Discover launchpad tokens (MemeJob `0.0.7891970` via `TokenCreated`/`TokenMigrated` event logs; HederaPump 7 launchpad contracts via `tokenCount()`/`allTokens(i)` eth_call over `https://mainnet.hashio.io/api`). Only tokens that **have a SaucerSwap pool** are kept.
  3. Pick the primary pool per tracked token = **deepest two-sided liquidity (`reserve_a_usd + reserve_b_usd`) across V1 and V2** (user rule 2026-12-04; old HBAR-quoted tiebreak removed). A pool change = a new epoch: logged, the new pool gets a 24 h backfill, and per-token readings are scoped to the new pool's data only.
  4. Incrementally fetch pool contract logs from the Mirror Node (`/api/v1/contracts/{cid}/results/logs`, cursor per pool in `state`), decode swaps + LP events, dedupe into SQLite.
  5. Resolve payer (top-level EOA `from`) per tx: narrow ±3 s timestamp window on `/contracts/results` + hash match, cached in `tx_payers`, capped at 200 txs/cycle so backfills spread over runs.
  6. Snapshot prices + pool liquidity for tracked tokens.
  7. Fetch token `total_supply` from the mirror node (`/tokens/{id}`, cached 10 min in `token_supply`) for market cap.
  8. Run trust checks (mirror node keys + holder concentration; 1 h cache, `trust_checks`) — see below.
  9. Compute the nine Petty Larceny readings (`readings.py`) per tracked token that passes the doc's Picker gate; write `out/verdicts.json` (atomic replace, one verdict per qualifying token).
- 429 handling: exponential backoff honoring `Retry-After`. No GeckoTerminal. No keys, no wallets, no txs, nothing written to chain.
- State: `meme_hedera.db` (tables: tokens, pools, launchpad_tokens, primary_pool, swaps, lp_events, snapshots, tx_payers, token_supply, trust_checks, contract_ids, state).

## Petty Larceny readings (wired 2026-12-04)

`readings.py` implements the nine readings **exactly** from `hubX/Petty_Larceny_Formulas.md`:

| Reading | Doc source | Turns positive when |
|---|---|---|
| Wake | Channel A Wake-Up V2 (robust log-price slope over the recent window, heat and reliability) | the token is heating up and the move is reliable → PROMOTED |
| Current Heat | Channel 3 #7 (same heat as Wake, display only) | never (display only) |
| Continuation | Channel R #5 (price, activity and buying legs, integrity check on the move holding) | the move keeps going with support |
| Short-Term Fade | Channel R #8 (cleaned log-price slopes, earlier stretch vs latest bins) | an earlier rise is clearly losing pace |
| Extension | Channel R #3 (base and peak on the cleaned log-price bin path, reset rule) | price is stretched well above its recent base |
| Pace Ignition | Channel R #2 (curve fit of trade counts over recent bins) | trading activity is accelerating |
| Exhaustion | Channel R #4 (level drop + negative slope + demand reversal + price retention) | the move shows clear signs of running out |
| Buy Juice | Channel 3 #1, **smaller trade blocks than the doc, per spec** (doc's constants kept as-is) | never (value only, no locked threshold) |
| Liquidity Deep Check | Channel 3 #3 (market cap, volume and recent net LP removal) | never (value only, no locked threshold) |

Exact thresholds and window sizes live in `readings.py` and `hubX/Petty_Larceny_Formulas.md`; outputs describe them in words only, and the numbers behind an UNRESOLVED or ineligible reading go to `logs/poller.out` (lines starting `detail`).

Implementation conventions (kept faithful to the doc):

- **No locked combined verdict exists** — the doc explicitly says the Channel R combination was dropped and the Channel 3 final verdict is "NONE, human decides". The `label` field in `verdicts.json` is therefore a **transparent triage overlay** built only from the doc's own locked positive thresholds + pre-pivot shape names: EXHAUSTED→`COOLED`, OVERHEATED→`HOT_STRETCHED`, HEALTHY_CONSOLIDATION→`COOLING`, SUPPORTED_MOMENTUM→`HOT`. It is a hint for a human operator, **not** an aggregate economic verdict. Every positive reading is named in `reason`.
- **Label rules (user, 2026-12-04):** `UNTRUSTED` is reserved for trust-check FAILURES and is never a fallback. A token with no positive pattern gets `NO_DATA` when any reading is UNRESOLVED, or `WAIT` when all readings resolved but nothing triggered. `HOT` is held back (reason says "TRUST BLOCK") while trust checks are UNRESOLVED.
- **Trust checks (user, 2026-12-04; mirror node `/tokens/{id}` + `/balances`, 1 h cache):**
  - Supply key allowing unlimited mint (`max_supply = 0`) **and** held by a plain account → flag. Not flagged for known protocol contract holders: WHBAR wrapper `0.0.1456985` (key holder of `0.0.1456986`), Stader staking contract for HBARX (decodes to `0.0.1412503`), stablecoin issuers USDC `0.0.456858`, USDT0 `0.0.10282787`.
  - Wipe/freeze/pause key held by a plain account → flag (all currently null for the 6 named tokens).
  - Top-10 holders > 50% → flag; contract holders excluded from both the numerator set and the denominator (method below); test skipped for WHBAR and stablecoins.
  - **Top-10 method (v2, 2026-12-04):** query only large holders — `/tokens/{id}/balances?account.balance=gt:{0.1% of total supply}&order=desc`, paginated. Top-10 is inside that set by construction, so no 10 k-holder cap. Contract holders (persistent `contract_ids` cache: per-holder `/contracts/{cid}` checks, seeded from the pools table, the known-contract list, and the 500-recent-contracts list) are excluded **and their balances are subtracted from the denominator**: share = top-10 large accounts ÷ (total supply − excluded large contract balances).
  - Missing evidence = **UNRESOLVED** — blocks HOT, is not UNTRUSTED. With this method the scan completes for all 6 tracked tokens (a few pages each).
  - Live results (2026-12-04 22:27 UTC, all complete): HBAR **TRUSTED** (supply key = WHBAR wrapper contract, top-10 skipped); **DOVU 12.9%, SAUCE 49.2%, HBARX 40.7% — all TRUSTED** (SAUCE sits just under the 50% line; 570 M of its 934 M supply is in large contract holders, mostly the V1/V2 pools); gib 25.3% TRUSTED; BONZO 86.8% **FAILED** (fails the Picker gate anyway).
  - Note: an interim v1 run (22:20 UTC) read SAUCE at 74.1% → UNTRUSTED. That was wrong: v1's contract exclusion relied on the 500-most-recent-contracts list, which does not include the older pool contracts. The per-holder check + pools-table seeding fixed it; kept here as a caution against trusting concentration numbers without verified contract exclusion.
- **Picker gate** (doc's Normal Picker): enough liquidity and daily trading, a valid primary pool and a usable price. As of 2026-12-04: **DOVU, SAUCE and HBAR qualify**; gib, BONZO and HBARX trade too little. If nothing qualifies, a single `NO_DATA` verdict is emitted.
- **Price path** = snapshots ∪ trade-implied prices (`usd_size / (out_amt if buy else in_amt)`) for the token's **primary pool only** (doc: pool epochs cannot be stitched). Binned into completed 3 m bins; Channel R base/peak and Fade slopes run on the 5-bin Hampel-cleaned log-price bin path.
- **M (market cap)** = mirror-node `total_supply` × priceUsd (verified: DOVU ≈ $3.8 M, SAUCE ≈ $6.8 M). **L (two-sided pool TVL)** = `reserve_a_usd + reserve_b_usd`.
- **LP deltas** for Liquidity Deep Check: `lp_events` mint → LPAdded, burn → LPRemoved (5/15/30 m, primary pools only). `collect` = fee withdrawal, excluded.
- A reading returns **UNRESOLVED** when its inputs are too thin (e.g. Buy Juice needs enough recent trades); it never guesses.
- **Buy Juice caveat:** the doc's constants were calibrated on SOL with larger trade blocks; per spec our blocks are smaller and the constants are unchanged. Interpret Buy Juice levels as directional, not absolute.
- **Flow reality check:** 24 h flow is thin (DOVU ~$111 k / 518 swaps ≈ 0.5 trade per 3 m bin). Trade-count readings (Pace Ignition, Buy Juice, Continuation-UA) are expected to run low or UNRESOLVED most of the time. That is the honest signal on this chain, not a bug.

## How to stop

```
tmux kill-session -t meme-hedera
```
(or `pgrep -f poller.py` then `kill <pid>`). Nothing else on this box is touched by this project.

## Tracked universe

HBAR (0.0.1456986), SAUCE (0.0.731861), DOVU (0.0.3716059), gib (0.0.7893707), BONZO (0.0.8279134), HBARX (0.0.834116), plus any MemeJob/HederaPump token with a SaucerSwap pool.
Currently: **6 tokens, 6 primary pools** (as of 2026-12-04 21:31 UTC epoch switch, deepest two-sided): SAUCE-HBAR V1 0.0.1461945, DOVU-HBAR V2 0.0.5328590, gib-HBAR V2 0.0.9774462, BONZO-HBAR V2 0.0.8315114, **HBARX-HBAR V2 0.0.3961531** (was V1 0.0.1463739; V2 is $4.32 M two-sided vs $2.29 M on V1 — the API list omits `tokenReserveA/B` for V2 pools, they live in `amountA/amountB`), and HBAR itself now resolves to the same HBARX-HBAR V2 pool (its deepest two-sided pool; the old pool had been winning only on the removed HBAR-quoted tiebreak). **0 launchpad tokens currently have a SaucerSwap pool.**

## Event decoding (verified against deployed sources + on-chain samples)

- **V1 pool** (`saucerswaplabs/saucerswaplabs-core`, UniswapV2Pair): `Swap(sender idx, a0In, a1In, a0Out, a1Out, to idx)` — data 4x uint256; `Mint(sender idx, amt0, amt1)`; `Burn(sender idx, amt0, amt1, to idx)`; `Sync(res0, res1)`. Cross-checked: data amounts == Sync reserve deltas, exact.
- **V2 pool** (concentrated liquidity, `saucerswaplabs-v2-core`): `Swap(sender idx, recipient idx, int256 amt0, int256 amt1, sqrtPriceX96, liquidity, tick)` — sign of amtN: negative = pool receives tokenN. **token0 = REST tokenA**, token1 = tokenB (verified by price math: 398.4 HBAR in, 25647 SAUCE out, ~$187). LP: `Mint`/`Burn`/`Collect` — the deployed contract emits data = `[position_id, amount0, amount1]` (master interface declares 3 fields; deployed adds the position id as first word). Token order verified against the pool's own custom `Transfer(address,address,uint256,address)` events.
- Buy/sell is stored per tracked token: the token entering the pool = sell, leaving = buy. `usd_size` = in-amount x in-token USD price.

## 24 h backfill sample (first 10 decoded swaps, newest first)

| epoch | pool | side | token | in | out | USD | payer |
|---|---|---|---|---|---|---|---|
| 1796411276 | 0.0.5328590 (v2) | sell | DOVU | 2786217.07 | 87.89 HBAR | $1037.49 | 0x...0000956b5a |
| 1796411043 | 0.0.5328590 (v2) | sell | DOVU | 2200000.00 | 68.85 HBAR | $819.21 | 0x...0000092454 |
| 1796410878 | 0.0.5328590 (v2) | sell | DOVU | 152096.41 | 4.74 HBAR | $56.64 | 0x...00009cb2bb |
| 1796410825 | 0.0.1461945 (v1) | buy | SAUCE | 107.25 HBAR | 691.42 | $5.01 | 0x...000049cd23 |
| 1796410774 | 0.0.5328590 (v2) | sell | DOVU | 56396.89 | 1.76 HBAR | $21.00 | 0x...0000925793 |
| 1796410713 | 0.0.5328590 (v2) | sell | DOVU | 815751.82 | 25.39 HBAR | $303.76 | 0x...0000925793 |
| 1796410635 | 0.0.1461945 (v1) | buy | SAUCE | 595.58 HBAR | 3840.18 | $27.84 | 0x...00009c8760 |
| 1796410601 | 0.0.1461945 (v1) | buy | SAUCE | 792.61 HBAR | 5112.01 | $37.05 | 0x...00007ad3b1 |
| 1796410458 | 0.0.1461945 (v1) | buy | SAUCE | 916.20 HBAR | 5911.05 | $42.83 | 0x...00009b49ce |
| 1796410428 | 0.0.1461945 (v1) | buy | SAUCE | 16.16 HBAR | 104.29 | $0.76 | 0x...0000a6b2cf |

24 h totals by primary pool: DOVU-HBAR $111,218 (518 swaps), SAUCE-HBAR $11,529 (254), gib-HBAR $3,058 (36), BONZO-HBAR $1,758 (14), HBARX-HBAR $135 (26). LP events: mints/burns/collects stored with USD size (271 rows in first backfill).

## Current verdicts

`out/verdicts.json` → one verdict per token passing the Picker gate (currently HBAR, DOVU, SAUCE), each with all nine readings, their sub-values, the label, trust state, and a reason string naming every positive reading. Single `NO_DATA` if no token qualifies. As of 2026-12-04 22:29 UTC: `NO_DATA:HBAR` (new epoch — 24 h of data, 1 reading UNRESOLVED), `WAIT:DOVU`, `WAIT:SAUCE` (all 9 readings resolved, flat tape, no positive pattern); trust: **all three TRUSTED** (DOVU 12.9% / SAUCE 49.2% / HBARX 40.7% top-10 large-account share, scans complete).

## BLOCKED / limitations (honest list)

1. **MemeJob `getAllMemeJobs()` is not callable** (REST call → CONTRACT_BYTECODE_EMPTY; eth_call → reverts FAIL_INVALID). Discovery is via `TokenCreated`/`TokenMigrated` event logs only; live per-token curve state cannot be read. As of 2026-12-04 no MemeJob token has a SaucerSwap pool (0 rows in `launchpad_tokens`).
2. **HederaPump:** token counts per launchpad = v1:1, v3:1, v4-legacy:15, v4-low:1 (others 0); **none have a SaucerSwap pool**, so none enter tracking. Router 0.0.10929855 is a SaucerSwap router, not an event source.
3. **LP transfers endpoint 404s for V1 LP tokens** (contract-locked LPs show no token transfers). LP activity is measured from pool `Mint`/`Burn`/`Collect` logs only — that is the reliable signal.
4. **LP logging scope = primary pools only** (6 pools now). SAUCE/HBARX are paired with ~1,600 satellite pools; polling all of them inside a 120 s cycle on the public mirror node is not feasible. Satellite-pool flow (e.g. JAM-SAUCE) is not captured, so Liquidity Deep Check LP deltas see only primary-pool mint/burns.
5. **Payer resolution** costs one Mirror Node query per tx (±3 s window, hash match) and is capped at 200/cycle; backfill payer coverage is still filling (trending to 100%). A handful of txs remain null per cycle (window edge) and are retried.
6. Public mirror node rate limits are global; the poller backs off on 429 but under heavy load a cycle can slip past 120 s. Cycle time observed: ~10 s normally, ~90 s with payer backfill, up to ~3 min on a trust-check refresh cycle (holder scans).
7. **Trust checks: contract exclusion is verified per holder but not exhaustive.** The `contract_ids` cache resolves each large holder via `/contracts/{cid}` (seeded by the pools table + known contracts + 500-recent list); a holder the endpoint can't confirm is conservatively counted as an account, so top-10 shares are, if anything, slightly overstated — the 50% flag remains safe. Concentration is over account-held supply (total minus large contract balances), which is the economically meaningful base for a memecoin.
8. **V2 pool reserves are not in the list's `tokenReserveA/B`** — they're in `amountA/amountB` (strings). Fixed in `ss_pools`/`num()`; if you ever see a V2 pool score $0 in scoping, that's the symptom.
9. **Label is an overlay, not a verdict** — the formula doc contains no locked combined verdict. `UNTRUSTED` is strictly a trust-failure label (never a fallback). Do not trade on `label` alone; read the nine readings and the trust state in `reason`, and decide.

## Files

```
~/hubx/meme-hedera/
  README.md              # run book for the next agent (run/stop, sources, decoding, trust rules, labels)
  poller.py              # the poller (run with --cycles N for one-shot tests)
  readings.py            # the nine Petty Larceny readings + shape labels (pure functions)
  poller.py.bak_noformulas  # pre-formula backup
  poller.py.bak_labels_v1   # pre label/trust/primary-pool-rule backup
  poller.py.bak_holdercap   # pre large-holder-scan backup
  meme_hedera.db         # SQLite state (token_supply, trust_checks, contract_ids)
  out/verdicts.json      # current verdicts (atomic writes)
  logs/poller.out        # runtime log (tmux stdout)
  .venv/                 # requests + eth_hash only
  REPORT.md              # this file
```

Formula source: `hubX/Petty_Larceny_Formulas.md` (kept in the local `Headquarters` folder; not copied to the VPS).
