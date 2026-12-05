# meme-hedera — run book for the next agent

Hedera token + memecoin data parser. **Read-only. No keys, no wallets, no transactions, nothing written to chain.** Work only inside `~/hubx/meme-hedera/`. Other tmux sessions on this box (`eth-trading`, `kizzy`) are other people's work — never touch them.

## What it does

Every 120 s (one "cycle"):
1. **Discover** — SaucerSwap REST `/tokens` (prices, decimals), `/pools` (V1), `/v2/pools` (V2); launchpad tokens via MemeJob `0.0.7891970` `TokenCreated`/`TokenMigrated` logs and HederaPump 7 launchpad contracts (`tokenCount()`/`allTokens(i)` eth_call via `https://mainnet.hashio.io/api`). A launchpad token is tracked only if it has a SaucerSwap pool (currently 0 do).
2. **Primary pool** per tracked token = **deepest two-sided liquidity (`reserve_a_usd + reserve_b_usd`) across V1 and V2** (user rule 2026-12-04; the old HBAR-quoted tiebreak is gone). A pool change = a **new epoch**: logged (`POOL EPOCH CHANGE ...`), the new pool gets a 24 h backfill, and all per-token readings are scoped to the new pool's data only (epochs are never stitched).
3. **Ingest** — incremental Mirror Node contract logs per pool (cursor per pool in `state` table; `next` links carry fresh timestamp windows — see `next_params_from_link`), decode swaps + LP events, dedupe into SQLite.
4. **Payers** — top-level EOA `from` per tx via ±3 s timestamp window on `/contracts/results` + match on `hash` (NOT `transaction_hash`), cached in `tx_payers`, capped 200/cycle.
5. **Snapshots** — per tracked token: priceUsd, both reserves in USD.
6. **Supply** — mirror node `/tokens/{id}` `total_supply` → market cap M (10-min cache, `token_supply`).
7. **Trust checks** (1 h cache, `trust_checks`) — see Trust rules below.
8. **Readings + verdicts** — nine Petty Larceny readings per token passing the Picker gate → `out/verdicts.json` (atomic write).

## Run / stop

```
# run (already running in tmux session `meme-hedera`)
tmux kill-session -t meme-hedera
cd ~/hubx/meme-hedera
tmux new-session -d -s meme-hedera ".venv/bin/python poller.py 2>&1 | tee -a logs/poller.out"

# one-shot N cycles for testing
./.venv/bin/python poller.py --cycles 2

# stop
tmux kill-session -t meme-hedera

# follow the log
tmux attach -t meme-hedera   # or: tail -f logs/poller.out
```

State is fully in `meme_hedera.db`; restarts are clean (cursors resume; a pool without a cursor gets a 24 h backfill).

## Files

```
poller.py            # the poller (all plumbing, trust checks, verdict writer)
readings.py          # the nine Petty Larceny readings + shape labels (pure functions)
poller.py.bak_*      # pre-change backups
meme_hedera.db       # SQLite: tokens, pools, launchpad_tokens, primary_pool, swaps,
                     #   lp_events, snapshots, tx_payers, token_supply, trust_checks, contract_ids, state
out/verdicts.json    # current verdicts (atomic replace)
logs/poller.out      # runtime log
.venv/               # requests + eth_hash only (no global pip)
REPORT.md            # findings report (keep current)
```

## Data sources

- `https://api.saucerswap.finance` — `/tokens`, `/pools`, `/v2/pools`. **Gotcha:** V2 list items carry reserves in `amountA/amountB` (strings); `tokenReserveA/B` are V1-only. V1 carries them as strings too. Cast with `num()`.
- `https://mainnet-public.mirrornode.hedera.com/api/v1` — `contracts/{cid}/results/logs`, `contracts/results`, `tokens/{id}`, `tokens/{id}/balances`, `contracts?limit=500` (capped). **Gotchas:**
  - timestamp filters must be lists: `params={"timestamp": ["gte:F", "lte:T"]}`.
  - `links.next` on `/balances` is a **relative path** — join onto the base URL (code in `fetch_trust`).
  - results rows key on `hash`, not `transaction_hash`; `sort`/`block_number` are not valid filters on `contracts/results`.
  - 429s are handled with `Retry-After` backoff; public limits are global — a cycle can exceed 120 s (observed up to ~3 min with trust refresh + payer backfill).
- `https://mainnet.hashio.io/api` — JSON-RPC `eth_call` for HederaPump discovery only.

## Event decoding (verified against deployed sources + on-chain samples)

- **V1** (`saucerswaplabs-core` UniswapV2Pair): `Swap(sender idx, a0In, a1In, a0Out, a1Out, to idx)` data = 4×uint256, topic0 `0xd78ad95f...`; `Mint(sender, amt0, amt1)`; `Burn(sender, amt0, amt1, to)`; `Sync(res0,res1)` — data amounts match Sync reserve deltas exactly.
- **V2** (`saucerswaplabs-v2-core` deployed revision): `Swap(sender idx, recipient idx, int256 amt0, int256 amt1, sqrtPriceX96, liquidity, tick)`; sign of amtN: negative = pool receives tokenN; **token0 = REST tokenA** (verified by price math). LP `Mint`/`Burn`/`Collect` data = `[position_id, amount0, amount1]` (deployed adds the position id; master interface has 3 fields) — confirmed against the pool's own custom `Transfer(address,address,uint256,address)` events (topic3=token).
- `swaps` stores one row per tracked token per tx (both pool tokens). `side` is relative to `token_id` (token leaving pool = buy). `usd_size` = in-leg USD. Trade-implied price = `usd_size / (out_amt if buy else in_amt)`.
- **V1 LP token transfers 404** (contract-locked) → LP activity comes from `Mint`/`Burn`/`Collect` logs only. `collect` = fee withdrawal, excluded from LP add/remove.

## Readings (Petty Larceny — `readings.py`, formula doc: local `Headquarters/hubX/Petty_Larceny_Formulas.md`)

Wake, Current Heat, Continuation, Short-Term Fade, Extension, Pace Ignition, Exhaustion, Buy Juice (blocks scaled 5×60 → **5×20** per spec; doc constants kept — directional, not absolute), Liquidity Deep Check.

Conventions: price path = snapshots ∪ trade-implied prices, **primary pool only**; binned into completed 3-min bins; Channel R base/peak and Fade slopes run on the 5-bin Hampel-cleaned log-price **bin path**; Wake/Current-Heat slope is per-minute (0.006), Channel R slopes per 3-min-bin-step; M = total_supply × priceUsd; L = `reserve_a_usd + reserve_b_usd`; LP deltas = mint/burn USD over 5/15/30 m on primary pools; readings return `UNRESOLVED` when inputs are too thin — never a guess.

## Trust rules (user rule 2026-12-04, mirror node only)

Per tracked token, 1 h cache (`trust_checks`):
- **Supply key**: if `max_supply = 0` (unlimited mint) AND the key resolves to a **plain account** → flag. Not flagged when held by a known protocol contract: WHBAR wrapper `0.0.1456985` (key holder for `0.0.1456986`), Stader staking contract (key holder for HBARX `0.0.834116` — decodes to `0.0.1412503`), stablecoin issuers USDC `0.0.456858`, USDT0 `0.0.10282787`. (Key list in `KNOWN_PROTOCOL_CONTRACTS`.)
- **Wipe/freeze/pause key** held by a plain account → flag. (Currently all null for the 6 named tokens.)
- **Top-10 holders > 50%** → flag; smart-contract holders excluded; test **skipped for WHBAR/stablecoins**.
  - **Method (2026-12-04 v2, no 10k cap):** query only large holders — `/tokens/{id}/balances?account.balance=gt:{0.1% of total supply}&order=desc` (balance-sorted), following pagination. The top-10 is inside this set by construction, so the scan completes in a few pages. Contract holders (from the persistent `contract_ids` cache: per-holder `/contracts/{cid}` check, seeded by the pools table + `KNOWN_PROTOCOL_CONTRACTS` + the 500-recent `/contracts` list) are **excluded and their balances subtracted from the denominator**: `top10_pct = sum(top10 large accounts) / (total_supply − excluded large contract balances)`.
  - First live results (2026-12-04 22:27 UTC, all `complete=1`): DOVU 12.9%, **SAUCE 49.2%** (just under the 50% flag line — 570 M of the 934 M supply sits in large contract holders, mostly the V1/V2 pools), HBARX 40.7%, gib 25.3%, BONZO 86.8% → **FAILED** (fails the Picker gate anyway). The earlier "SAUCE 74.1% UNTRUSTED" interim reading was wrong: the v1 scan's contract exclusion used only the 500-recent-contracts list, which does not include the older pool contracts.
- **Missing evidence = UNRESOLVED** — blocks `HOT`, is not `UNTRUSTED`. With the large-holder method the concentration scan completes for all 6 tracked tokens (a handful of pages each); UNRESOLVED would only appear if the balances endpoint itself fails.

Key decoding: `supply_key` etc. come back as `{"_type": "ProtobufEncoded", "key": "0a..."}` — the hex is an HTS `Key` oneof: field 1 = KeyList, field 2 = Ed25519, field 3 = contract_id (varint), field 4 = account_id. Decode in `_decode_key`; HBAR's decodes to contract `0.0.1456985` (the WHBAR wrapper), as expected.

## Labels

Verdict labels (one per Picker-qualifying token; `NO_DATA` alone if none qualify):
- **HOT / HOT_STRETCHED / COOLING / COOLED** — the doc's four pre-pivot shapes (SUPPORTED_MOMENTUM / OVERHEATED / HEALTHY_CONSOLIDATION / EXHAUSTED) built only from the doc's locked positive thresholds.
- **WAIT** — readings resolved, no positive pattern triggered (or positives present but no locked shape).
- **NO_DATA** — no positive pattern AND readings are UNRESOLVED (or no token passes the Picker gate).
- **UNTRUSTED** — **only** when a trust check FAILS. Never a fallback.
- `HOT` is suppressed (reason notes "TRUST BLOCK") while trust is UNRESOLVED.
- The doc has **no locked combined verdict** ("human decides") — the label is a shape overlay, not an economic verdict. `reason` names every positive reading and the trust state.

**Picker gate** (doc's Normal Picker): liquidity ≥ $5,000; 24 h txs ≥ 100 (token-level, all pools); usable primary pool + price. Currently DOVU, SAUCE, HBAR qualify; gib/BONZO/HBARX don't (thin flow).

## Known limits (honest)

- 24 h flow is thin (DOVU ~0.5 trade per 3-min bin) → trade-count readings (Pace Ignition, Buy Juice, Continuation-UA) run low/UNRESOLVED most of the time. That is the correct signal.
- LP logging = primary pools only (satellite pools for SAUCE/HBARX ≈ 1,600 — infeasible per cycle).
- Holder-concentration is computed over **account-held supply** (total minus large contract-holder balances). If a large holder is a contract beyond the known/pools/500-recent lists and the per-holder `/contracts/{cid}` check can't confirm it, it is conservatively counted as an account. The 500-recent-contracts list is a secondary hint only; the persistent `contract_ids` cache is what keeps re-checks cheap.
- `contracts?limit=500` is a cap; contract holders beyond it may be miscounted as accounts (noted in `notes` when it hits the cap).
- Payer coverage fills gradually (200 txs/cycle cap).
- MemeJob `getAllMemeJobs()` is not callable; discovery is event-log-only.
- Buy Juice uses 20-trade blocks (spec) with SOL-calibrated constants — directional only.

## Next steps (if you're the next agent)

1. Keep the session alive; check `tail logs/poller.out` for `cycle error` (the `database is locked` errors at 21:26/21:28 were caused by an external ad-hoc script holding a write — the poller self-heals; don't run other writers against `meme_hedera.db` while it runs).
2. If a new launchpad token appears with a pool, it auto-enters tracking; trust-check + Picker apply the same way.
3. Trust checks now complete for all tracked tokens via the large-holder method (0.1% filter + contract exclusion). If a new token's scan ever reports UNRESOLVED, check `logs/poller.out` for balances-endpoint errors; the `contract_ids` cache makes re-runs cheap.
4. Formula doc changes → update `readings.py` (pure functions, unit-testable offline) before touching the poller.
5. REPORT.md and this file should be updated whenever behavior changes; push copies to local `Headquarters/hubX/meme-hedera/` on request.
