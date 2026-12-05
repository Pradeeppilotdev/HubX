-- /eth-trading data layer schema. Every row carries source + timestamp.
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS tokens (
  address TEXT PRIMARY KEY, symbol TEXT, name TEXT, decimals INTEGER,
  source TEXT NOT NULL, ts TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS discovery_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, source TEXT NOT NULL,
  window_start INTEGER, window_end INTEGER,
  hour_rows INTEGER, candidates INTEGER, eligible INTEGER, status TEXT, notes TEXT
);

CREATE TABLE IF NOT EXISTS pool_candidates (
  run_id INTEGER NOT NULL, protocol TEXT NOT NULL, pool TEXT NOT NULL,
  token0 TEXT, token1 TEXT, sym0 TEXT, sym1 TEXT, fee_tier INTEGER,
  tvl_usd REAL, vol24_usd REAL, tx24 INTEGER, swaps24_ge100 INTEGER,
  eligible INTEGER, reject_reason TEXT,
  source TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (run_id, pool)
);

CREATE TABLE IF NOT EXISTS top_tokens (
  run_id INTEGER NOT NULL, rank INTEGER NOT NULL, token TEXT NOT NULL, symbol TEXT,
  vol24_usd REAL, pool_count INTEGER, pool TEXT NOT NULL, protocol TEXT NOT NULL,
  pool_tvl_usd REAL, quote_token TEXT, quote_symbol TEXT, epoch_id TEXT NOT NULL,
  source TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (run_id, rank)
);

-- One row per (token, authoritative pool) tenure. Closed when the pool changes or the token drops out.
CREATE TABLE IF NOT EXISTS pool_epochs (
  epoch_id TEXT PRIMARY KEY, chain TEXT NOT NULL, token TEXT NOT NULL, symbol TEXT,
  pool TEXT NOT NULL, protocol TEXT NOT NULL, token_is0 INTEGER NOT NULL,
  quote_token TEXT NOT NULL, quote_symbol TEXT, token_decimals INTEGER, quote_decimals INTEGER,
  start_ts INTEGER NOT NULL, end_ts INTEGER, end_reason TEXT,
  source TEXT NOT NULL, ts TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS swaps (
  chain TEXT NOT NULL, block INTEGER NOT NULL, block_ts INTEGER, tx_hash TEXT NOT NULL,
  log_index INTEGER NOT NULL, pool TEXT NOT NULL, protocol TEXT NOT NULL, epoch_id TEXT NOT NULL,
  side TEXT NOT NULL,                 -- buy|sell of the tracked token, from the trader's view
  token_amount REAL NOT NULL,         -- absolute, token units
  quote_amount REAL NOT NULL,         -- absolute, quote-token units
  usd_value REAL, exec_price REAL,    -- exec_price = quote per token
  exec_price_usd REAL,
  sender TEXT, recipient TEXT, origin TEXT,   -- never merged
  source TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (chain, tx_hash, log_index)
);
CREATE INDEX IF NOT EXISTS swaps_pool_block ON swaps(pool, block, log_index);

CREATE TABLE IF NOT EXISTS lp_events (
  chain TEXT NOT NULL, block INTEGER NOT NULL, block_ts INTEGER, tx_hash TEXT NOT NULL,
  log_index INTEGER NOT NULL, pool TEXT NOT NULL, protocol TEXT NOT NULL, epoch_id TEXT NOT NULL,
  kind TEXT NOT NULL,                 -- mint|burn
  token_amount REAL, quote_amount REAL, usd_value REAL, liquidity TEXT,
  tick_lower INTEGER, tick_upper INTEGER,
  owner TEXT, sender TEXT, recipient TEXT, origin TEXT,
  source TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (chain, tx_hash, log_index)
);
CREATE INDEX IF NOT EXISTS lp_pool_block ON lp_events(pool, block, log_index);

-- Durable cursors: last (block, log_index) fully ingested per stream (stream = kind:epoch_id).
CREATE TABLE IF NOT EXISTS cursors (
  stream TEXT PRIMARY KEY, epoch_id TEXT NOT NULL, pool TEXT NOT NULL,
  block INTEGER NOT NULL, log_index INTEGER NOT NULL, block_ts INTEGER NOT NULL,
  source TEXT NOT NULL, ts TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS gaps (
  id INTEGER PRIMARY KEY AUTOINCREMENT, stream TEXT NOT NULL, pool TEXT,
  from_block INTEGER, from_ts INTEGER, to_block INTEGER, to_ts INTEGER,
  reason TEXT NOT NULL, opened_ts TEXT NOT NULL, resolved_ts TEXT, resolution TEXT,
  source TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS token_day (
  token TEXT NOT NULL, date INTEGER NOT NULL, protocol TEXT NOT NULL,
  price_usd REAL, volume_usd REAL, tvl_usd REAL,
  source TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (token, date, protocol)
);

CREATE TABLE IF NOT EXISTS token_perf (
  token TEXT NOT NULL, asof_date TEXT NOT NULL, symbol TEXT, protocol TEXT,
  price_usd REAL, r7d REAL, r30d REAL, r90d REAL, r1y REAL, ytd REAL, days_available INTEGER,
  source TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (token, asof_date)
);

CREATE TABLE IF NOT EXISTS perp_ctx (
  poll_ts INTEGER NOT NULL, coin TEXT NOT NULL, token TEXT, symbol TEXT, size_mult INTEGER,
  funding REAL, open_interest REAL, mark_px REAL, oracle_px REAL, premium REAL,
  day_ntl_vlm REAL, max_leverage INTEGER,
  source TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (poll_ts, coin)
);

CREATE TABLE IF NOT EXISTS kv (
  k TEXT PRIMARY KEY, v TEXT, source TEXT NOT NULL, ts TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS errors (
  id INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT, source TEXT NOT NULL, message TEXT, ts TEXT NOT NULL
);

-- ================= Step 2: pot discovery + signals =================
CREATE TABLE IF NOT EXISTS gmgn_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, calls_ok INTEGER, calls_failed INTEGER,
  tokens INTEGER, filters TEXT, status TEXT, notes TEXT, source TEXT NOT NULL
);
-- Every ranking provenance: one row per (run, window, metric, token).
CREATE TABLE IF NOT EXISTS gmgn_obs (
  run_id INTEGER NOT NULL, window TEXT NOT NULL, metric TEXT NOT NULL, order_by TEXT NOT NULL, rank INTEGER NOT NULL,
  token TEXT NOT NULL, symbol TEXT, price REAL, volume REAL, swaps INTEGER, buys INTEGER, sells INTEGER,
  liquidity REAL, market_cap REAL, holder_count INTEGER, top10_rate REAL, price_change REAL,
  is_honeypot INTEGER, buy_tax REAL, sell_tax REAL, creation_ts INTEGER, launchpad_platform TEXT,
  observed_ts INTEGER NOT NULL, source TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (run_id, window, metric, token)
);
-- Every factory-verified pool found for a candidate token (runner-ups persisted).
CREATE TABLE IF NOT EXISTS venue_pools (
  pool TEXT PRIMARY KEY, venue TEXT NOT NULL, factory TEXT NOT NULL, fee_tier INTEGER,
  token TEXT NOT NULL, quote TEXT NOT NULL, token_is0 INTEGER NOT NULL,
  token_decimals INTEGER, quote_decimals INTEGER,
  liq_usd REAL, price_usd REAL, price_quote REAL, token_bal REAL, quote_bal REAL,
  created_ts INTEGER, created_block INTEGER, created_source TEXT,
  swaps24 INTEGER, vol24_usd REAL, stats_source TEXT, last_swap_ts INTEGER,
  checked_ts INTEGER NOT NULL, source TEXT NOT NULL, ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS venue_pools_token ON venue_pools(token);
CREATE TABLE IF NOT EXISTS fresh_pools (
  pool TEXT PRIMARY KEY, venue TEXT NOT NULL, factory TEXT NOT NULL, token0 TEXT, token1 TEXT, fee_tier INTEGER,
  created_block INTEGER NOT NULL, created_ts INTEGER, tx_hash TEXT, source TEXT NOT NULL, ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS security_cache (
  token TEXT PRIMARY KEY, status TEXT NOT NULL,       -- PASS | FAIL | UNRESOLVED
  fail_reasons TEXT, is_honeypot TEXT, cannot_sell_all TEXT, buy_tax REAL, sell_tax REAL,
  is_blacklisted TEXT, is_mintable TEXT, owner_address TEXT, hidden_owner TEXT, transfer_pausable TEXT,
  holder_count INTEGER, top10_rate REAL, raw TEXT, fetched_ts INTEGER NOT NULL, source TEXT NOT NULL, ts TEXT NOT NULL
);
-- Picker verdict per token per run (pass/fail counts come from here).
CREATE TABLE IF NOT EXISTS picker_results (
  run_id INTEGER NOT NULL, token TEXT NOT NULL, symbol TEXT, lane TEXT, passed INTEGER NOT NULL, fail_reasons TEXT,
  score REAL, pool TEXT, venue TEXT, liq_usd REAL, swaps24 INTEGER, vol24_usd REAL, security TEXT,
  source TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (run_id, token)
);
CREATE TABLE IF NOT EXISTS pot (
  token TEXT PRIMARY KEY, symbol TEXT, lane TEXT NOT NULL, kind TEXT NOT NULL,   -- kind: pot | major
  group_name TEXT, status TEXT NOT NULL,                  -- active | untrusted | removed
  entered_ts INTEGER NOT NULL, removed_ts INTEGER, remove_reason TEXT,
  score REAL, absent_runs INTEGER DEFAULT 0, liq_fail_runs INTEGER DEFAULT 0, last_run_id INTEGER,
  epoch_id TEXT, source TEXT NOT NULL, ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pot_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, token TEXT NOT NULL, symbol TEXT,
  event TEXT NOT NULL, reason TEXT, score REAL, source TEXT NOT NULL, ts TEXT NOT NULL
);
-- 2-minute on-chain observations of each tracked pool (price + reserves).
CREATE TABLE IF NOT EXISTS price_obs (
  epoch_id TEXT NOT NULL, obs_ts INTEGER NOT NULL, block INTEGER NOT NULL, price_quote REAL, price_usd REAL,
  token_bal REAL, quote_bal REAL, liq_usd REAL, source TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (epoch_id, obs_ts)
);
CREATE TABLE IF NOT EXISTS funding_hist (
  coin TEXT NOT NULL, time_ms INTEGER NOT NULL, funding REAL, premium REAL, source TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (coin, time_ms)
);
CREATE TABLE IF NOT EXISTS readings (
  token TEXT NOT NULL, calc_ts INTEGER NOT NULL, epoch_id TEXT, payload TEXT NOT NULL, source TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (token, calc_ts)
);
CREATE TABLE IF NOT EXISTS wake_state (
  epoch_id TEXT PRIMARY KEY, state TEXT NOT NULL, promoted_ts INTEGER, h REAL, r REAL, updated_ts INTEGER NOT NULL,
  source TEXT NOT NULL, ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS verdict_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT NOT NULL, symbol TEXT, label TEXT NOT NULL, prev_label TEXT,
  call_ts INTEGER NOT NULL, price_at_call REAL, readings TEXT, reason TEXT,
  price_1h REAL, price_6h REAL, price_24h REAL, ret_1h REAL, ret_6h REAL, ret_24h REAL,
  source TEXT NOT NULL, ts TEXT NOT NULL
);

-- Uniswap v4 pools (PoolManager Initialize events with an approved quote side); id_ok = PoolId hashes from its key
CREATE TABLE IF NOT EXISTS v4_pools (
  pool_id TEXT PRIMARY KEY, currency0 TEXT NOT NULL, currency1 TEXT NOT NULL, fee INTEGER NOT NULL, tick_spacing INTEGER NOT NULL,
  hooks TEXT NOT NULL, created_block INTEGER NOT NULL, tx_hash TEXT, id_ok INTEGER NOT NULL, source TEXT NOT NULL, ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS v4_pools_c0 ON v4_pools(currency0);
CREATE INDEX IF NOT EXISTS v4_pools_c1 ON v4_pools(currency1);
CREATE TABLE IF NOT EXISTS v4_tickmaps (
  pool_id TEXT PRIMARY KEY, block INTEGER NOT NULL, ticks TEXT NOT NULL, source TEXT NOT NULL, ts TEXT NOT NULL
);

-- Extra pools whose swaps feed the readings (the main pool stays pool_epochs; it alone drives liquidity, sizing,
-- trust and the action). One row per (pool, stint); swap cursors use stream "swap:<epoch_id>".
CREATE TABLE IF NOT EXISTS read_pools (
  epoch_id TEXT PRIMARY KEY, token TEXT NOT NULL, symbol TEXT, pool TEXT NOT NULL, protocol TEXT NOT NULL, venue TEXT,
  token_is0 INTEGER NOT NULL, quote_token TEXT NOT NULL, token_decimals INTEGER, quote_decimals INTEGER,
  main_epoch_id TEXT NOT NULL, share24 REAL, vol24_usd REAL, start_ts INTEGER NOT NULL, end_ts INTEGER, end_reason TEXT,
  source TEXT NOT NULL, ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS read_pools_main ON read_pools(main_epoch_id, end_ts);
