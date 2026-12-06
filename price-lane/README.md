# HubX price lane

One verdict per liquid Hyperliquid perp (top 50 by 24h notional), refreshed every 15 min, each with a one-line reason and an action block. "Nothing qualifies" is a valid answer. SPEC.md is the source of truth.

- `run.sh`: one full pass. `loop.sh`: every 15 min (tmux session `price-lane`).
- `src/store.py`: API (1.5 s spacing, backoff) and the SQLite store (`data/price_lane.sqlite`: bars 1d/4h/1h, funding, 15-min OI/mark/premium snapshots, per-coin state).
- `src/engine.py`: readings (trend, volatility, position, 4h timing, funding, cross-venue, premium, OI matrix, Petty Larceny modifiers, book depth).
- `src/decide.py`: decision table, hysteresis (leave buffers, 2-refresh confirmation, 60-min dwell; state persisted in SQLite), action blocks with the rev-2 invalidation and trade-quality gate, market summary.
- `src/track.py`: episodes (one per published verdict change), insert-only 24h/7d scores, baselines, bootstrap intervals, `out/episodes.jsonl`.
- `src/liqs.py` + `liqs.sh`: forward-only Binance USD-M liquidation feed (`/market/ws/!forceOrder@arr`) into the same store; tmux session `price-liqs`. Totals are a lower bound (Binance sends at most one snapshot per symbol per second). Tags only, never a block; WARMING_UP until 95% of the last 24h is covered.
- Outputs: `out/verdicts.json` (same shape as the other lanes), `out/summary.json`, `out/leaderboards.json`, `out/track_record.json`, `out/episodes.jsonl` (append-only; the shop front posts it to HCS, this lane never does). All pushed by `~/hubx/sync-to-pilot.sh`.
- Thresholds: `config.local.json` (gitignored, never committed).
- `src/derivs.py` + `src/bnfeed.py`: SPEC section 12 derivatives layer. Once per closed 1h bar it tops up Binance USD-M and spot 1h klines (taker-buy quote volume for CVD), OI and account / top-trader long/short ratios as known at the bar close, Binance funding and Deribit DVOL (BTC), then computes per-coin trend states (Theil-Sen slopes over a short and a long window, z against the coin's own prior slopes) and the BUY_ZONE / SHORT_ZONE blocks, confirms and size-only readings. Blocks turn a zone into WAIT; confirms and size-only readings change the action block (`derivatives`, `size_multiplier`, widened stop); in `full` mode the stop has an ATR(14, 1h) floor and t1 must clear a minimum move. Open zones are re-checked at each closed 4h bar (`exit_review`). Missing inputs are UNKNOWN and never fire a rule; coins without a Binance perp run with the layer inert. Switch: `deriv_layer` in config (off / b13 / full). Seeded once from the backtest download so the z windows start warm; slopes are cached in `deriv_slopes`.
- `backtest/`: historical replay of the live engine (BACKTEST, never mixed with the live track record). `fetch.py` (Hyperliquid candles + funding), `binance_ingest.py` (Codex's Binance download -> `data/bn.sqlite`), `fill_rest.py` (holes filled from Binance REST), `layer_precompute.py` (section 12 layer per coin per hour), `replay.py` (`BT_MODE` = price / deriv / b13 / full), `report_md.py`, `compare_md.py`, `compare_layer.py`. Data, downloads, outputs and logs are gitignored.

Implementation choices where SPEC.md is silent:
- Funding z uses `max(sd_30d, funding_std_floor)`; the floor is one Hyperliquid baseline funding unit (0.0000125/h, about 11% APR). The raw z is published next to it as `z_raw_no_floor`.
- Hyperp/pre-launch detection: a coin with no Binance/Bybit perp in `predictedFundings` is excluded as "suspected hyperp" (override with `force_include`).
- Wake uses 4h notional volume (base volume x close) against the median of the same 4h UTC slot over the prior 30 days.
- Exhaustion: close up over 12 x 4h, Theil-Sen slope of the last 6 4h notional volumes < 0, Theil-Sen slope of base OI sampled every 4h over 24h < 0.
- Short-Term Fade (1h, tag only): in the last 6 closed 1h bars, a bar with range >= 2 x ATR1h closing in its bottom third after a 12h run-up of >= 2 x ATR1h.
- EXTENDED_DOWN gets the mirror leave buffer (holds while dist < -1.75).
- Section 8 rev 2: the entry zone is clipped to stay 0.25 x ATR4h clear of the invalidation; if no zone is left the setup fails the gate ("no room").
- Liquidation tags: "long flush in progress" when 24h long liquidations >= 1% of OI (USD) and >= 2x short liquidations (downgrades BUY_ZONE); "short squeeze in progress" mirrors it (downgrades SHORT_ZONE).
- Scoring: price at time t = open of the first 1h bar at or after t; path bars start at the first full hour after publish; a bar touching both t1 and invalidation is a LOSS. AVOID/EXTENDED are scored as "no long" (side -1); EXTENDED_DOWN as "no short" (side +1). The random-entry baseline is computed at publish time from the 90 days of 1h bars before it and stored with the episode.
- Episodes opened when the track record started (2026-12-05) use that moment as their publish time and say so in `note`.
- On the very first evaluation of a coin (no saved state) the candidate is published directly ("seed"); afterwards every change goes through confirmation and dwell.

## Honest caveat
The trend-pullback engine and thresholds are standard practice, set in advance, not tuned on history. The track record is the proof, and it starts at zero. Positioning signals are used to avoid crowded trades, not to predict direction.
