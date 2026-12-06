# HubX price lane

One verdict per liquid Hyperliquid perp (top 50 by 24h notional), refreshed every 15 min, each with a one-line reason and an action block. "Nothing qualifies" is a valid answer. Thresholds live in a local config file that is never committed; published reasons describe each check in words, and the numbers behind them go to an internal log.

- `run.sh`: one full pass. `loop.sh`: every 15 min (tmux session `price-lane`).
- `src/store.py`: API (1.5 s spacing, backoff) and the SQLite store (`data/price_lane.sqlite`: bars 1d/4h/1h, funding, 15-min OI/mark/premium snapshots, per-coin state).
- `src/engine.py`: readings (trend, volatility, position, 4h timing, funding, cross-venue, premium, OI matrix, Petty Larceny modifiers, book depth).
- `src/decide.py`: decision table, hysteresis (leave buffers, confirmation over consecutive refreshes, a minimum dwell; state persisted in SQLite), action blocks with the invalidation and trade-quality gate, market summary.
- `src/track.py`: episodes (one per published verdict change), insert-only 24h/7d scores, baselines, bootstrap intervals, `out/episodes.jsonl`.
- `src/liqs.py` + `liqs.sh`: forward-only Binance USD-M liquidation feed (`/market/ws/!forceOrder@arr`) into the same store; tmux session `price-liqs`. Totals are a lower bound (Binance sends at most one snapshot per symbol per second). Tags only, never a block; WARMING_UP until the last 24h is covered.
- `src/derivs.py` + `src/bnfeed.py`: the derivatives layer. Its purpose is to keep the desk out of trades that positioning and order flow argue against, and to size down trades they don't support. Once per closed 1h bar it reads Binance USD-M and spot candles (taker-buy volume for CVD), open interest, account and top-trader long/short ratios, Binance funding and, for BTC, Deribit DVOL, and classifies each series as rising, falling or flat against the coin's own history. A zone is turned into WAIT when the flow contradicts it (for example spot sellers in control under a long, or spot buyers lifting price under a short); a zone the flow agrees with is marked confirmed; otherwise the zone is published at reduced size. In a squeeze-prone tape the stop is widened and the size cut so the dollar risk is unchanged. Open zones are re-checked at each closed 4h bar. Missing inputs never fire a rule; coins without a Binance perp run with the layer inert.
- `backtest/`: historical replay of the live engine (labelled BACKTEST, never mixed with the live track record): candles and funding, a Binance history loader with gaps filled from public REST, the derivatives layer computed per coin per hour, replays with and without it, and comparison reports. Data, downloads, outputs and logs are not committed.
- Outputs: `out/verdicts.json` (same shape as the other lanes), `out/summary.json`, `out/leaderboards.json`, `out/track_record.json`, `out/episodes.jsonl` (append-only; the shop front posts it to HCS, this lane never does). All pushed by `~/hubx/sync-to-pilot.sh`.

Implementation notes:
- Funding z uses `max(sd_30d, funding_std_floor)`; the floor is a configured minimum spread. The raw z is published next to it as `z_raw_no_floor`.
- Hyperp/pre-launch detection: a coin with no Binance/Bybit perp in `predictedFundings` is excluded as "suspected hyperp" (override with `force_include`).
- Wake uses 4h notional volume (base volume x close) against the median of the same 4h UTC slot.
- Exhaustion: price up over two days while 4h notional volume and base OI both trend down.
- Short-Term Fade (1h, tag only): a recent wide-range 1h bar closing in its bottom third after a run-up.
- EXTENDED_DOWN gets the mirror leave buffer.
- The entry zone is clipped to stay clear of the invalidation; if no zone is left the setup fails the gate ("no room").
- Liquidation tags: "long flush in progress" when 24h long liquidations are large relative to OI and dominate short liquidations (downgrades BUY_ZONE); "short squeeze in progress" mirrors it (downgrades SHORT_ZONE).
- Longs: trend-pullback longs are switched off (`WAIT`) because they showed a negative edge after costs in the backtest; a pre-set alternative long rule also failed its test, so the lane publishes no longs for now.
- Scoring: price at time t = open of the first 1h bar at or after t; path bars start at the first full hour after publish; a bar touching both t1 and invalidation is a LOSS. AVOID/EXTENDED are scored as "no long" (side -1); EXTENDED_DOWN as "no short" (side +1). The random-entry baseline is computed at publish time from a window of 1h bars before it and stored with the episode.
- Episodes opened when the track record started (2026-12-05) use that moment as their publish time and say so in `note`.
- On the very first evaluation of a coin (no saved state) the candidate is published directly ("seed"); afterwards every change goes through confirmation and dwell.

## Honest caveat
The trend-pullback engine and thresholds are standard practice, set in advance, not tuned on history. The track record is the proof, and it starts at zero. Positioning signals are used to avoid crowded trades, not to predict direction.
