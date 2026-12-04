# eth-trading — Step 1 data layer report

Generated 2026-12-04 19:02 UTC from `data/eth.db` (2.4 MB). Ethereum mainnet only. The layer is read-only, with no wallets and no signals.

## Contents at a glance

- Collecting since 2026-12-04 18:46 UTC. Discovery has run 3 times.
- 1,446 swaps and 44 LP events (mints and burns) across 22 pool epochs, 20 of them open.
- Source mix for swaps: graph:v2 24, graph:v3 1,422
- Daily price rows: 6,612. Perp snapshots: 26.

## Current top 20 (discovery run 3, 2026-12-04 18:53 UTC)

The run scanned 5,355 pool-hours across Uniswap v2 and v3. 179 pools had at least 100 transactions, and 144 of those passed every filter: at least 100 swaps in 24 hours (checked exactly), at least $100k TVL, not stable/stable, and quoted in WETH, WBTC or a USD stablecoin.

| # | Token | 24h vol (all eligible pools) | Pools | Authoritative pool | Proto | Pair | Pool TVL | Epoch |
|---|---|---|---|---|---|---|---|---|
| 1 | WETH | $264.3M | 12 | `0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640` | v3 | WETH/USDC | $312.6M | `…:1` |
| 2 | WBTC | $126.3M | 8 | `0xcbcdf9626bc03e24f779434178a73a0b4bad62ed` | v3 | WBTC/WETH | $128.2M | `…:1` |
| 3 | wstETH | $28.7M | 1 | `0x109830a1aaad605bbf02a9dfa7b0b92ec2fb7daa` | v3 | wstETH/WETH | $6.2M | `…:1` |
| 4 | cirBTC | $25.1M | 3 | `0xcceef8a17d01e0097bd1ab51687754c86456363b` | v3 | cirBTC/WBTC | $14.6M | `…:1` |
| 5 | cbBTC | $21.2M | 3 | `0xe8f7c89c5efa061e340f2d2f206ec78fd8f7e124` | v3 | cbBTC/WBTC | $8.2M | `…:1` |
| 6 | weETH | $10.9M | 1 | `0x202a6012894ae5c288ea824cbc8a9bfb26a49b93` | v3 | weETH/WETH | $3.8M | `…:1` |
| 7 | tBTC | $10.1M | 2 | `0x73a38006d23517a1d383c88929b2014f8835b38b` | v3 | tBTC/WBTC | $5.1M | `…:1` |
| 8 | UNI | $4.9M | 5 | `0x1d42064fc4beb5f8aaf85f4617ae8b3b5b8bd801` | v3 | UNI/WETH | $24.9M | `…:1` |
| 9 | XAUt | $4.6M | 4 | `0x6546055f46e866a4b9a4a13e81273e3152bae5da` | v3 | XAUt/USDT | $3.5M | `…:1` |
| 10 | kBTC | $4.6M | 1 | `0x64869c8d4b7c5a6a2f102c9fceea7f7de846b672` | v3 | kBTC/WBTC | $10.5M | `…:1` |
| 11 | PAXG | $3.4M | 4 | `0x9c4fe5ffd9a9fc5678cfbd93aa2d4fd684b67c4c` | v2 | PAXG/WETH | $9.4M | `…:1` |
| 12 | PEPE | $2.8M | 2 | `0x11950d141ecb863f01007add7d1a342041227b58` | v3 | PEPE/WETH | $22.8M | `…:1` |
| 13 | LINK | $2.6M | 4 | `0xa6cc3c2531fdaa6ae1a3ca84c2855806728693e8` | v3 | LINK/WETH | $39.6M | `…:1` |
| 14 | AAVE | $2.1M | 4 | `0x5ab53ee1d50eef2c1dd3d5402789cd27bb52c1bb` | v3 | AAVE/WETH | $11.9M | `…:1` |
| 15 | NEAR | $1.8M | 2 | `0xee8aaa362a75fbf8e0a38a50ddc27f38551e16ea` | v3 | NEAR/USDC | $1.2M | `…:1` |
| 16 | SHFL | $1.1M | 1 | `0xd0a4c8a1a14530c7c9efdad0ba37e8cf4204d230` | v3 | SHFL/USDC | $8.9M | `…:1` |
| 17 | wTAO | $753,002 | 4 | `0x433a00819c771b33fa7223a5b3499b24fbcd1bbc` | v3 | wTAO/WETH | $6.9M | `…:1` |
| 18 | ADI | $698,263 | 1 | `0x41a561b972039a9ccb975a4c17b84c9f95099e15` | v3 | ADI/USDC | $2.8M | `…:1` |
| 19 | ENA | $589,069 | 1 | `0xc3db44adc1fcdfd5671f555236eae49f4a8eea18` | v3 | ENA/WETH | $4.5M | `…:1` |
| 20 | SDLR | $575,516 | 1 | `0x32b16ffa899ac5fd40d798abbafb4ee59de88fb1` | v3 | SDLR/USDC | $676,674 | `…:1` |

Epoch IDs have the form `eth:<token address>:<n>`. When a token's authoritative pool changes, or the token drops out of the top 20, its epoch closes and a new one starts. Every swap and LP row carries its epoch ID.

Pools rejected in this run: tvl<100k (24), stable/stable (8), no_quote_asset (2), swaps24<100 (1).

## 10 sample decoded swaps

These are the latest swaps, one per pool where possible. Side is from the trader's view of the tracked token. Sender, recipient and origin are stored as separate fields.

| Block | Time (UTC) | Tx | Log | Token | Side | Token amt | Quote amt | Exec price | USD | Sender | Recipient | Origin | Source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 26558740 | 18:59:35 | `0xe3cb…ebca` | 678 | kBTC | buy | 0.729331 | 0.72836 WBTC | 0.998669 | $35,642 | `0x51c7…2a7f` | `0x51c7…2a7f` | `0xbe66…14c8` | graph:v3 |
| 26558740 | 18:59:35 | `0xe014…6d18` | 321 | WBTC | sell | 0.693973 | 22.02 WETH | 31.74 | $33,962 | `0xe592…1564` | `0x0827…2085` | `0xbd09…d969` | graph:v3 |
| 26558748 | 19:01:11 | `0x8557…42dd` | 1000 | cbBTC | sell | 0.5009 | 0.500155 WBTC | 0.998512 | $24,442 | `0x8f10…f996` | `0x8f10…f996` | `0x44fb…66cb` | graph:v3 |
| 26558748 | 19:01:11 | `0xa3dc…2e40` | 469 | tBTC | buy | 0.485191 | 0.484029 WBTC | 0.997605 | $23,654 | `0xa9c7…491d` | `0xa9c7…491d` | `0x6d16…90a8` | graph:v3 |
| 26558738 | 18:59:11 | `0x94dd…823a` | 226 | wstETH | sell | 3.39 | 4.23 WETH | 1.25 | $6,512 | `0x5a60…bb10` | `0x9008…ab41` | `0xc8ad…00ee` | graph:v3 |
| 26558710 | 18:53:35 | `0xc29e…a561` | 150 | PAXG | buy | 1.71 | 4.15 WETH | 2.43 | $6,407 | `0x51c7…2a7f` | `0x51c7…2a7f` | `0xe2e7…f7d8` | graph:v2 |
| 26558617 | 18:34:59 | `0x08d3…2e7b` | 384 | wTAO | buy | 34.01 | 3.61 WETH | 0.106189 | $5,598 | `0x2361…de85` | `0x2361…de85` | `0x492b…cdde` | graph:v3 |
| 26558748 | 19:01:11 | `0x243b…d42d` | 503 | cirBTC | buy | 0.0680529 | 0.067966 WBTC | 0.998723 | $3,321 | `0xbc1d…c973` | `0xbc1d…c973` | `0xd90a…607e` | graph:v3 |
| 26558749 | 19:01:23 | `0xc25b…2686` | 407 | WETH | sell | 1.34 | 2,056.12 USDC | 1,538.91 | $2,055 | `0x0000…8198` | `0x0000…49d7` | `0x8ffa…f24f` | graph:v3 |
| 26558727 | 18:56:59 | `0x021c…5d9a` | 1073 | AAVE | sell | 19.00 | 1.07 WETH | 0.0560601 | $1,642 | `0xe592…1564` | `0x006d…b000` | `0x2e5e…57e2` | graph:v3 |

## Year performance (Uniswap tokenDayData, last 365 days)

Returns use the subgraph's daily USD price. The 1y and YTD columns are blank when the token's history doesn't reach back far enough.

| Token | Price | 7d | 30d | 90d | 1y | YTD | Days | Src |
|---|---|---|---|---|---|---|---|---|
| WETH | $1,546.55 | -6.8% | -36.2% | -37.8% | -50.7% | -48.0% | 367 | graph:v3 |
| WBTC | $49,687.37 | -16.9% | -38.1% | -37.8% | -46.2% | -43.1% | 367 | graph:v3 |
| wstETH | $1,935.58 | -6.7% | -36.0% | -37.3% | -49.5% | -46.8% | 367 | graph:v3 |
| cirBTC | $49,629.28 | -17.0% | -38.3% | — | — | — | 80 | graph:v3 |
| cbBTC | $49,619.54 | -16.9% | -38.2% | -37.9% | -46.3% | -43.3% | 367 | graph:v3 |
| weETH | $1,716.67 | -6.6% | -36.3% | -37.3% | -49.5% | -46.7% | 367 | graph:v3 |
| tBTC | $49,586.65 | -16.8% | -38.2% | -37.9% | -46.3% | -43.4% | 367 | graph:v3 |
| UNI | $4.10 | -14.8% | -46.3% | -41.9% | -31.3% | -27.3% | 367 | graph:v3 |
| XAUt | $3,736.52 | +2.2% | -7.4% | -15.6% | -11.2% | -13.5% | 367 | graph:v3 |
| kBTC | $49,738.93 | -16.7% | -38.1% | -37.8% | — | — | 212 | graph:v3 |
| PAXG | $3,731.95 | +2.3% | -7.9% | -16.0% | -11.5% | -13.9% | 367 | graph:v2 |
| PEPE | $3.15247e-06 | -10.7% | -36.7% | -13.1% | -33.9% | -21.9% | 367 | graph:v3 |
| LINK | $8.27 | -11.4% | -27.9% | -31.4% | -42.1% | -32.5% | 367 | graph:v3 |
| AAVE | $86.97 | -9.0% | -34.1% | -35.5% | -54.5% | -40.5% | 367 | graph:v3 |
| NEAR | $3.17 | +4.8% | -21.5% | +44.2% | +77.1% | +109.2% | 367 | graph:v3 |
| SHFL | $0.29971 | -10.6% | -20.3% | -0.3% | -25.5% | +10.2% | 367 | graph:v3 |
| wTAO | $162.64 | -12.5% | -30.5% | -31.0% | -45.0% | -25.8% | 367 | graph:v3 |
| ADI | $6.99 | -2.3% | -13.2% | -14.3% | — | +448.3% | 356 | graph:v3 |
| ENA | $0.094942 | -8.4% | -47.5% | -44.8% | -66.5% | -52.6% | 367 | graph:v3 |
| SDLR | $1.56 | +5.1% | — | — | — | — | 92 | graph:v3 |

## Derivatives sample (Hyperliquid, latest poll)

Poll at 2026-12-04 18:58:19 UTC. Funding is the hourly rate. OI is in coin units, so k-coins count 1000 tokens per unit.

| Coin | Token | Funding (1h) | ≈ APR | Open interest | OI (USD) | Mark | Oracle | Premium | 24h ntl vol |
|---|---|---|---|---|---|---|---|---|---|
| BTC | WBTC | 0.0013% | +11.0% | 47,877.19 | $2,349.7M | 49,078.30 | 49,094.00 | -0.019% | $9,983.7M |
| ETH | WETH | 0.0013% | +11.0% | 817,079.09 | $1,261.7M | 1,544.20 | 1,544.50 | -0.006% | $1,364.2M |
| NEAR | NEAR | 0.0013% | +11.0% | 38,042,315.40 | $119.7M | 3.15 | 3.15 | +0.000% | $117.5M |
| AAVE | AAVE | 0.0013% | +11.0% | 361,492.90 | $31.3M | 86.59 | 86.63 | -0.012% | $7.4M |
| LINK | LINK | -0.0001% | -1.1% | 3,366,795.00 | $27.6M | 8.21 | 8.21 | -0.038% | $5.8M |
| ENA | ENA | -0.0015% | -13.6% | 246,342,074.00 | $23.3M | 0.094669 | 0.09475 | -0.044% | $13.9M |
| PAXG | PAXG | -0.0006% | -5.0% | 5,212.03 | $19.5M | 3,742.00 | 3,744.40 | -0.053% | $5.3M |
| UNI | UNI | -0.0025% | -22.2% | 3,758,166.60 | $15.3M | 4.08 | 4.09 | -0.067% | $13.2M |
| kPEPE | PEPE | -0.0041% | -36.1% | 4,021,871,600.00 | $12.6M | 0.003129 | 0.003132 | -0.064% | $7.5M |

Top-20 tokens with no Hyperliquid perp: wstETH, cirBTC, cbBTC, weETH, tBTC, XAUt, kBTC, SHFL, wTAO, ADI, SDLR. LSTs and wrapped BTC (wstETH, weETH, cbBTC and similar) are deliberately not mapped to ETH or BTC perps.

## Gaps and errors

- Gaps recorded: 0. Open: 0.
- Logged errors: 0.
- Latest subgraph lag behind chain head, in blocks: v3 0, v2 0.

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

