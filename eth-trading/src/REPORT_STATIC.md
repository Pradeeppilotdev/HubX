## How it runs

The VPS runs one process, `src/run.py`, inside tmux session `eth-trading`. A shell loop restarts it 15 seconds after a crash. Because there is only one process, each source has one rate budget:

| Source | Budget |
|---|---|
| GMGN | 1.2 s pacing, honours `X-RateLimit-Reset` |
| Graph | 1 req/s |
| publicnode | 2/s |
| Tenderly public | 2/s |
| BlockPI public | 1/s |
| drpc | 1/s |
| GoPlus | 1 batch call per 25 s |
| Multicall `eth_call` batches | alternate publicnode / Tenderly to share load |
| Uniswap Trading API | 4/s (key limit measured at 6/s), at most 150 per cycle, hard stop at 14,500 per UTC day. HOT, HOT_STRETCHED and COOLING are re-quoted every cycle, WAIT every 30 min, any token at once when its label changes |
| Hyperliquid | 0.5/s |

| Job | Every | What it does |
|---|---|---|
| derivs | 5 min | Hyperliquid `metaAndAssetCtxs` for pot tokens and majors (ETH and BTC always). Hourly, also backfills 7d of `fundingHistory` and 26h of 1h candles |
| pot | 1 h | 12 GMGN rankings, the incremental Uniswap v4 `Initialize` index, a scan for new pools, pool resolution (factory-verified for v2/v3/PancakeSwap, PoolId-verified for v4, with v4 reserves from the tick map), 24h stats, GoPlus (gate-passers and incumbents only), Picker, rotation, and epochs for the pot and majors |
| tracking + signals | 2 min | `eth_getLogs` for Swap/Mint/Burn on every open epoch (Uniswap v2, Uniswap v3, PancakeSwap v3) and Swap/ModifyLiquidity on the v4 PoolManager by PoolId, plus a 2-minute on-chain price and reserve observation. Then readings, thin-pool sizing (on-chain quotes, every 10 min), verdicts, `out/verdicts.json`, `out/leaderboards.json`, `verdict_history` and the scorer. Every 10 min, the track record (`src/trackrecord.py`) scores each verdict change at 1h/6h/24h and writes `out/track_record.json` |
| yearperf | 6 h | `tokenDayData` for 365 days, giving 7d/30d/90d/1y/YTD returns for the pot and majors |

**Ingestion change from step 1.** With 50+ pools, polling swaps through the subgraph would break the 3,300 queries/day Graph budget. Tracking is now **on-chain first**, through free public RPCs. The Uniswap subgraphs are the fallback for Uniswap pools. PancakeSwap and Uniswap v4 have no fallback, so an RPC outage there leaves a gap row. Graph now does only discovery stats and year data, at about 40–50 queries an hour.

**Cursors and gaps** are unchanged from step 1. Each stream (`swap|mint|burn:<epoch_id>`) keeps a durable `(block, log_index)` cursor, and rows are keyed by `(chain, tx_hash, log_index)`. A new epoch backfills 2h, so the 120m readings packet is full immediately. Failures write open `gaps` rows that close when the range is backfilled.

**Verification.**
- *Uniswap decoder (step 1):* 288 swaps and 6 LP events decoded identically to the subgraph.
- *PancakeSwap v3 Swap decoder (7 data words, with `protocolFeesToken0/1`):* checked against the actual ERC-20 Transfer amounts in each transaction receipt. 38 of 38 transaction groups matched to the raw integer unit, and the Uniswap v3 control matched 40 of 40.
- *Event topics:* the PancakeSwap v3 Swap and Uniswap v3 Burn topics were read from real receipts. PancakeSwap Mint/Burn use the Uniswap v3 event signatures.
- *Uniswap v4 decoder:* checked like PancakeSwap, against the ERC-20 Transfers into and out of the PoolManager in each receipt. Only transactions whose PoolManager events were all Swaps were used, with deltas summed per currency.
  - All 153 checked transactions matched to the raw integer unit, 0 mismatches: 43 hook-free and 24 hooked transactions on both legs, plus 59 hook-free and 27 hooked native-ETH pools on the ERC-20 leg (native ETH isn't an ERC-20 transfer).
  - The Swap amounts are the swapper's deltas, so they are negated into pool flow.
  - PoolIds recomputed from their keys matched 300 of 300, and all three v4 topics were seen live from the PoolManager.
- *v4 reserves:* the tick map must reproduce the live in-range liquidity exactly. That held for 299 of 300 measured pools; the other one is UNRESOLVED.
- *Pool state:* live prices agree across all three venues (WETH ≈ $1,556 on each).
- *Cursor resume after the step-2 restart:* WETH, UNI and LINK continued from their exact pre-stop cursor (for example WETH 26559112 → next swap 26559113), with 0 duplicates and 0 open gaps.

## Known limits

- **Uniswap v4 discovery is on-chain.** The official v4 subgraph reports indexing errors and refuses entity queries, so pools come from PoolManager `Initialize` events (about 157k pools with an approved quote side). Tenderly serves those over 200k–500k-block ranges.
- **v4 reserves are position principal.** They're computed from the full tick map at the current price, excluding uncollected fees; v2/v3 use `balanceOf`, which includes fees. A pool whose tick map can't reproduce the live in-range liquidity (or needs more than 8,000 bitmap words) has reserves UNRESOLVED.
- **v4 custom hooks fail closed.** Any non-zero hooks address is unknown hook logic. Such a pool is used only when the token has no usable hook-free pool, and the verdict is then UNTRUSTED.
- **The v4 pre-filter.** Spam v4 pools are cut by in-range depth: only the 3 deepest per token get the exact tick-map measurement.
- **USD prices.** Stablecoins count as $1. WETH uses the Hyperliquid ETH mark (fresh within 15 minutes). Bin prices are trade execution prices, so the pool fee is included.
- **Market cap (M)** comes from GMGN's latest observation. Majors usually have none, so Buy Juice and Liquidity Deep Check are UNRESOLVED for them.
- **OI history** exists only from our own 5-minute polls, so the 24h OI direction stays UNRESOLVED until 24h of polls exist.
- **The pot job** blocks the 2-minute cycle for about 4 minutes once an hour (single process, shared budgets). No data is lost, because the cursors catch up on the next cycle.
- **Uniswap API quotes.** Actions for tradeable labels use live Trading API quotes. The API's own `priceImpact` isn't used: we measure impact against our main pool's mid, net of route fees, tax and any fixed offset. The API routes Uniswap pools only, so PancakeSwap main pools are compared with Uniswap routes.
- **Pools read.** The trade-based readings merge swaps from every active approved pool of the token with at least 5% of 24h volume. Hooked or unverified v4 pools are excluded. The main (deepest verified) pool alone drives liquidity, sizing, trust, the action and the price observations. Each verdict lists `main_pool` and `pools_read` with their 24h volume shares.
- **Trust.** Trust is security + pool authority + pool stability, and pool size isn't part of it. Only a security FAIL makes a verdict UNTRUSTED. Pending security keeps the verdict, with `security: "pending"` and the reason suffix "security check pending". A main-pool change within 24h is UNTRUSTED only if the new pool is shallower or unverified. A move to a deeper verified pool keeps the verdict with a note, and so does a move where only the old pool's depth is unknown.
- **Security fallback.** GoPlus omits honeypot and sell tax for most proxy contracts. honeypot.is fills them; a token it can't simulate stays pending and is retried every 50 minutes.

## Stop / restart / inspect

```bash
ssh -i /Applications/js-practice/driftline-aws.pem ubuntu@16.192.212.67
cd ~/hubx/eth-trading
./stop.sh                  # clean stop (SIGINT, then kill the tmux session)
./start.sh                 # start; cursors resume from data/eth.db
tmux attach -t eth-trading # watch live (detach: Ctrl-b d)
tail -f logs/collector.log # job log; logs/restarts.log lists crash restarts
python3 src/report.py      # regenerate this report
```

To start from scratch, stop the collectors and then delete `data/eth.db*`. Only the database holds state.
