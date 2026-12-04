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
