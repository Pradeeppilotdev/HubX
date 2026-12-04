## How it runs

The VPS runs one process, `src/run.py`, inside tmux session `eth-trading`. A shell loop restarts it 15 seconds after a crash. Because there is only one process, each source has exactly one rate budget: Graph 1 req/s, publicnode 4/s, drpc 2/s, Hyperliquid 0.5/s. Every request retries 5 times with exponential backoff (jittered, capped at 60 s, honouring `Retry-After`).

| Job | Every | What it does |
|---|---|---|
| discovery | 1 h | Builds 24h pool stats from `poolHourDatas` and `pairHourDatas`, checks the swap count exactly with aliased queries, ranks tokens, and pins each authoritative pool under a pool epoch |
| tracking | 2 min | Sends one aliased subgraph query per protocol to fetch swaps, mints and burns for every open epoch since its cursor, paged by timestamp |
| derivs | 5 min | Calls Hyperliquid `metaAndAssetCtxs` for funding, OI, mark, oracle and premium. ETH and BTC are always stored because they're the USD references |
| yearperf | 6 h | Pulls `tokenDayDatas` for 365 days and computes 7d, 30d, 90d, 1y and YTD returns |

**Cursors.** Each stream has its own cursor, `(block, log_index)`, keyed as `swap|mint|burn:<epoch_id>`. Cursors live in SQLite and advance in the same transaction as the rows they cover, so a crash resumes exactly where it stopped. Rows are keyed by `(chain, tx_hash, log_index)`, so a re-fetch can never duplicate one. A new epoch backfills one hour before discovery picked it.

**Fallback.** The subgraph is skipped for a cycle if it errors or falls more than 100 blocks behind the head. In that case tracking switches to `eth_getLogs` on free public RPCs: publicnode first, then drpc, in calls of at most 10 pools × 100 blocks and at most 300 blocks per cycle. Block timestamps and transaction origins come from `eth_getBlockByNumber(full)`. I checked the decoder against the subgraph over 100 blocks: 288 swaps and 6 LP events matched, and every field was identical, including side, amounts, price, sender, recipient, origin and ticks.

**Gaps.** If both sources fail for a stream, an open row goes into `gaps` and the cursor stays where it is. The next successful fetch backfills the range and marks the gap `backfilled:<source>`. A page of more than 1,000 events inside one second can't be paged by timestamp, so it's recorded as `unrecoverable_page_limit` rather than skipped silently.

## Known limits

- **USD value.** Subgraph rows use the subgraph's `amountUSD`. RPC rows use quote amount × quote price: stablecoins count as $1, WETH uses the v3 bundle price if it's under 15 minutes old and the Hyperliquid ETH mark otherwise, and WBTC uses the Hyperliquid BTC mark.
- **v2 LP origin.** The v2 subgraph doesn't expose `origin` on mints and burns, so it's null on subgraph-sourced v2 LP rows. The RPC path fills it.
- **Pegged pairs.** Pairs such as wstETH/WETH, cbBTC/WBTC and tBTC/WBTC aren't stable/stable, so they stay in the ranking. Filter them in the signal step if you don't want them.
- **Graph quota.** The system uses about 55k gateway queries a month (tracking about 43k, discovery about 11k, yearperf under 1k), which is under the 100k free tier.
- **Closed epochs.** When an epoch closes, tracking stops at the last cursor. There's no final drain.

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
