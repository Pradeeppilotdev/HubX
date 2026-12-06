#!/usr/bin/env python3
"""
Hedera token + memecoin data parser (read-only).
Sources:
  - SaucerSwap REST:        https://api.saucerswap.finance   (tokens, pools, v2/pools)
  - Hedera Mirror Node:     https://mainnet-public.mirrornode.hedera.com/api/v1  (contract logs, results)
  - Hashio JSON-RPC:        https://mainnet.hashio.io/api   (HederaPump token discovery via eth_call)
NO GeckoTerminal. Read-only: no wallets, keys, transactions, or chain writes.

Event layouts (verified against deployed contract sources + on-chain samples):
  V1 pool (saucerswaplabs/saucerswaplabs-core UniswapV2Pair.sol):
    Swap(address indexed sender, uint256 amount0In, uint256 amount1In,
         uint256 amount0Out, uint256 amount1Out, address indexed to)
      -> topic1=sender topic2=to  data=[a0In,a1In,a0Out,a1Out]
    Mint(address indexed sender, uint256 amount0, uint256 amount1)
    Burn(address indexed sender, uint256 amount0, uint256 amount1, address indexed to)
    Sync(uint112,uint112)
  V2 pool (saucerswaplabs-v2-core, deployed revision):
    Swap(address indexed sender, address indexed recipient, int256 amount0,
         int256 amount1, uint160 sqrtPriceX96, uint128 liquidity, int24 tick)
      -> sign of amountN: negative = pool receives tokenN, positive = pool sends tokenN
      -> token0 == REST tokenA, token1 == REST tokenB (verified by price math)
    Mint(topic1=sender,topic2=owner,topic3=recipient, data=[posId, amount0, amount1])
    Burn(topic1=owner,topic2=tickLo,topic3=tickHi, data=[posId, amount0, amount1])
    Collect(topic1=owner,topic2=recipient,topic3=?, data=[posId, amount0, amount1])
    Transfer(address,address,uint256,address) custom: topic3=token, data=amount
"""
import json, os, sqlite3, sys, time
import requests
from eth_hash.auto import keccak

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "meme_hedera.db")
OUT_DIR = os.path.join(BASE, "out")
LOG_PATH = os.path.join(BASE, "logs", "poller.log")
POLL_SECS = 120
BACKFILL_HOURS = 24          # initial history
MAX_PAGES_BACKFILL = 10      # 1000 logs/pool on backfill
MAX_PAGES_NORMAL = 4         # 400 logs/pool per normal cycle

MIRROR = "https://mainnet-public.mirrornode.hedera.com/api/v1"
SSWAP = "https://api.saucerswap.finance"
RPC = "https://mainnet.hashio.io/api"

HBAR = "0.0.1456986"          # WHBAR
NAMED = {HBAR: "HBAR", "0.0.731861": "SAUCE", "0.0.3716059": "DOVU",
         "0.0.7893707": "gib", "0.0.8279134": "BONZO", "0.0.834116": "HBARX"}
MEMEJOB_CID = "0.0.7891970"
PUMP_CONTRACTS = [  # (label, num)
    ("v1", 10923845), ("v2", 10924256), ("v3", 10924285), ("v4", 10924813),
    ("v4-fixed", 10925851), ("v4-legacy", 10925881), ("v4-low", 10931032),
]

# ---- event topic0s (verified hashes) ----
T_SWAP_V1   = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
T_MINT_V1   = "0x" + keccak(b"Mint(address,uint256,uint256)").hex()
T_BURN_V1   = "0x" + keccak(b"Burn(address,uint256,uint256,address)").hex()
T_SYNC_V1   = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"
T_SWAP_V2   = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
T_MINT_V2   = "0x7a53080ba414158be7ec69b987b5fb7d07dee101fe85488f0853ae16239d0bde"
T_BURN_V2   = "0x0c396cd989a39f4459b5fa1aed6a9a8dcdbc45908acfd67e028cd568da98982c"
T_COLLECT_V2= "0x70935338e69775456a85ddef226c395fb668b63fa0115f5f20610b388e6ca9c0"
T_MJ_CREATED  = "0x" + keccak(b"TokenCreated(address,address,bool)").hex()
T_MJ_MIGRATED = "0x" + keccak(b"TokenMigrated(address,address,uint256,uint256)").hex()
T_HP_MIGRATED = "0x" + keccak(b"Migrated(address,address,uint256,uint256)").hex()

def evm(num): return "0x" + format(int(num), "040x")
def from_evm(addr): return "0.0.%d" % int(addr[-40:], 16)
def s256(w):
    v = int(w)
    return v - (1 << 256) if v >= (1 << 255) else v
def words(data, n):
    d = data[2:]
    return [int(d[i*64:(i+1)*64], 16) for i in range(min(n, len(d)//64))]

def next_params_from_link(link):
    """Mirror-node next links carry a fresh timestamp window (or a page param).
    Returns new params dict or None."""
    if not link: return None
    try:
        qs = link.split("?", 1)[1]
        from urllib.parse import parse_qs
        d = parse_qs(qs)
        ts = d.get("timestamp")
        if ts:
            params = {"timestamp": ts, "limit": 100}
            if "page" in d: params["page"] = d["page"][0]
            return params
        if "page" in d:
            return {"page": d["page"][0], "limit": 100}
    except Exception:
        return None
    return None

def log(msg):
    line = "[%s] %s" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), msg)
    print(line, flush=True)

def get(url, params=None, tries=4):
    """GET with 429/Retry-After backoff. Returns Response or None."""
    delay = 5
    for _ in range(tries):
        try:
            r = requests.get(url, params=params, timeout=30)
        except Exception as e:
            log("GET %s error: %s" % (url.split("?")[0], e)); time.sleep(delay); continue
        if r.status_code == 429:
            ra = r.headers.get("Retry-After")
            wait = int(ra) if ra and ra.isdigit() else delay
            log("429 on %s -> backoff %ss" % (url.split("?")[0], wait)); time.sleep(wait)
            delay = min(delay * 2, 60); continue
        return r
    return None

def rpc_call(to, data, tries=3):
    for i in range(tries):
        try:
            r = requests.post(RPC, json={"jsonrpc":"2.0","id":1,"method":"eth_call",
                                         "params":[{"to":to,"data":data},"latest"]}, timeout=25)
            j = r.json()
            return j.get("result")
        except Exception:
            time.sleep(3 * (i + 1))
    return None

# ---------------- DB ----------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS tokens (
  id TEXT PRIMARY KEY, symbol TEXT, name TEXT, decimals INTEGER,
  price_usd REAL, first_seen REAL, last_update REAL);
CREATE TABLE IF NOT EXISTS pools (
  id TEXT PRIMARY KEY, version TEXT, token_a TEXT, token_b TEXT,
  fee INTEGER, first_seen REAL, last_update REAL);
CREATE TABLE IF NOT EXISTS launchpad_tokens (
  id TEXT PRIMARY KEY, source TEXT, symbol TEXT, contract TEXT,
  created_ts TEXT, migrated INTEGER DEFAULT 0, pool_id TEXT, first_seen REAL);
CREATE TABLE IF NOT EXISTS primary_pool (
  token_id TEXT PRIMARY KEY, pool_id TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS swaps (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pool_id TEXT, pool_version TEXT, token_id TEXT, ts REAL, tx_hash TEXT, block INTEGER,
  side TEXT, in_token TEXT, in_amt REAL, out_token TEXT, out_amt REAL,
  usd_size REAL, payer TEXT, source TEXT,
  UNIQUE(pool_id, tx_hash, block, token_id, in_amt, out_amt));
CREATE TABLE IF NOT EXISTS lp_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pool_id TEXT, pool_version TEXT, ts REAL, tx_hash TEXT, block INTEGER,
  type TEXT, amt0 REAL, amt1 REAL, usd_size REAL, payer TEXT,
  UNIQUE(pool_id, tx_hash, block, type, amt0, amt1));
CREATE TABLE IF NOT EXISTS snapshots (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, token_id TEXT, pool_id TEXT,
  price_usd REAL, liq_usd REAL, reserve_a_usd REAL, reserve_b_usd REAL);
CREATE TABLE IF NOT EXISTS tx_payers (tx_hash TEXT PRIMARY KEY, payer TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS token_supply (token_id TEXT PRIMARY KEY, supply_units REAL, ts REAL);
CREATE TABLE IF NOT EXISTS contract_ids (cid TEXT PRIMARY KEY, kind TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS trust_checks (token_id TEXT PRIMARY KEY, ts REAL,
  supply_key_kind TEXT, supply_holder TEXT, admin_keys_flagged TEXT,
  top10_pct REAL, top10_flagged INTEGER, holders_scanned INTEGER,
  holders_complete INTEGER, holders_sum REAL, notes TEXT);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS ix_swaps_pool_ts ON swaps(pool_id, ts);
CREATE INDEX IF NOT EXISTS ix_swaps_token_ts ON swaps(token_id, ts);
CREATE INDEX IF NOT EXISTS ix_snap_ts ON snapshots(ts);
"""

def db():
    c = sqlite3.connect(DB_PATH)
    c.executescript(SCHEMA)
    return c

def st_get(c, k, dflt=None):
    r = c.execute("SELECT value FROM state WHERE key=?", (k,)).fetchone()
    return r[0] if r else dflt

def st_set(c, k, v):
    c.execute("INSERT OR REPLACE INTO state(key,value) VALUES(?,?)", (k, str(v)))

# ---------------- discovery ----------------
def ss_tokens(c):
    r = get(SSWAP + "/tokens")
    if not r or not r.ok: return {}
    now = time.time()
    out = {}
    for t in r.json():
        out[t["id"]] = t
        c.execute("INSERT INTO tokens(id,symbol,name,decimals,price_usd,first_seen,last_update) "
                  "VALUES(?,?,?,?,?,?,?) "
                  "ON CONFLICT(id) DO UPDATE SET symbol=excluded.symbol, name=excluded.name, "
                  "decimals=excluded.decimals, price_usd=excluded.price_usd, last_update=excluded.last_update",
                  (t["id"], t.get("symbol"), t.get("name"), t.get("decimals"),
                   t.get("priceUsd"), now, now))
    c.commit()
    return out

def num(x):
    """Reserve fields come back as strings on some SaucerSwap endpoints."""
    try:
        return int(x)
    except (TypeError, ValueError):
        return 0

def ss_pools(c):
    now = time.time()
    out = {}
    for ver, path in (("v1", "/pools"), ("v2", "/v2/pools")):
        r = get(SSWAP + path)
        if not r or not r.ok: continue
        for p in r.json():
            ta, tb = p["tokenA"], p["tokenB"]
            if ver == "v2":
                res_a = num(p.get("amountA") or p.get("tokenReserveA"))
                res_b = num(p.get("amountB") or p.get("tokenReserveB"))
            else:
                res_a = num(p.get("tokenReserveA"))
                res_b = num(p.get("tokenReserveB"))
            out[p["contractId"]] = {
                "id": p["contractId"], "version": ver,
                "token_a": ta["id"], "token_b": tb["id"], "fee": p.get("fee"),
                "ta": ta, "tb": tb, "res_a": res_a, "res_b": res_b,
            }
            c.execute("INSERT INTO pools(id,version,token_a,token_b,fee,first_seen,last_update) "
                      "VALUES(?,?,?,?,?,?,?) "
                      "ON CONFLICT(id) DO UPDATE SET version=excluded.version, "
                      "token_a=excluded.token_a, token_b=excluded.token_b, last_update=excluded.last_update",
                      (p["contractId"], ver, ta["id"], tb["id"], p.get("fee"), now, now))
    c.commit()
    return out

def pool_liq_usd(p, toks):
    pa = toks.get(p["token_a"], {}).get("priceUsd") or 0
    pb = toks.get(p["token_b"], {}).get("priceUsd") or 0
    ra = p["res_a"] / (10 ** (p["ta"].get("decimals") or 0)) * pa
    rb = p["res_b"] / (10 ** (p["tb"].get("decimals") or 0)) * pb
    # liq = two-sided TVL (rule: deepest reserve_a_usd + reserve_b_usd)
    return ra + rb, ra, rb

def discover_launchpad(c, toks):
    """MemeJob + HederaPump tokens; keep only those with a SaucerSwap pool."""
    pool_by_token = {}
    for row in c.execute("SELECT id, token_a, token_b FROM pools").fetchall():
        pool_by_token.setdefault(row[1], []).append(row[0])
        pool_by_token.setdefault(row[2], []).append(row[0])
    now = time.time()

    # MemeJob: TokenCreated + TokenMigrated logs (all time, capped)
    mj_tokens = {}
    for ev, t0 in (("created", T_MJ_CREATED), ("migrated", T_MJ_MIGRATED)):
        page = None; count = 0
        while count < 200:
            params = {"topic0": t0, "limit": 100}
            if page: params["page"] = page
            r = get(MIRROR + f"/contracts/{MEMEJOB_CID}/results/logs", params=params)
            if not r or not r.ok: break
            d = r.json(); logs = d.get("logs", [])
            count += len(logs)
            for lg in logs:
                if len(lg.get("topics", [])) < 2: continue
                tok = from_evm(lg["topics"][1])
                rec = mj_tokens.setdefault(tok, {"created": None, "migrated": None})
                rec[ev] = lg["timestamp"]
            nxt = d.get("links", {}).get("next")
            page = nxt.split("page=")[1] if nxt else None
            if not page: break
    for tok, rec in mj_tokens.items():
        pl = pool_by_token.get(tok)
        if not pl: continue  # no SaucerSwap pool -> out of scope
        sym = toks.get(tok, {}).get("symbol")
        c.execute("INSERT INTO launchpad_tokens(id,source,symbol,contract,created_ts,migrated,pool_id,first_seen) "
                  "VALUES(?,?,?,?,?,?,?,?) "
                  "ON CONFLICT(id) DO UPDATE SET pool_id=excluded.pool_id, migrated=excluded.migrated",
                  (tok, "memejob", sym, MEMEJOB_CID, rec.get("created"),
                   1 if rec.get("migrated") else 0, pl[0], now))

    # HederaPump: tokenCount + allTokens via eth_call; Migrated logs for pool mapping
    hp_tokens = {}
    for label, num in PUMP_CONTRACTS:
        n = rpc_call(evm(num), "0x9f181b5e")
        if n is None or n == "0x": continue
        for i in range(int(n, 16)):
            a = rpc_call(evm(num), "0x634282af9f" + format(i, "064x"))
            if a and len(a) >= 42:
                hp_tokens.setdefault(from_evm(a[-40:]), {}).setdefault("contract", label)
    for label, num in PUMP_CONTRACTS:
        r = get(MIRROR + f"/contracts/0.0.{num}/results/logs",
                params={"topic0": T_HP_MIGRATED, "limit": 100})
        if r and r.ok:
            for lg in r.json().get("logs", []):
                if len(lg.get("topics", [])) < 2: continue
                tok = from_evm(lg["topics"][1])
                if tok in hp_tokens:
                    hp_tokens[tok]["migrated"] = lg["timestamp"]
    for tok, rec in hp_tokens.items():
        pl = pool_by_token.get(tok)
        if not pl: continue
        sym = toks.get(tok, {}).get("symbol")
        c.execute("INSERT INTO launchpad_tokens(id,source,symbol,contract,created_ts,migrated,pool_id,first_seen) "
                  "VALUES(?,?,?,?,?,?,?,?) "
                  "ON CONFLICT(id) DO UPDATE SET pool_id=excluded.pool_id, migrated=excluded.migrated",
                  (tok, "hederapump", sym, rec.get("contract"), None,
                   1 if rec.get("migrated") else 0, pl[0], now))
    c.commit()

# ---------------- pool scoping ----------------
def scope(c):
    """(tracked tokens, primary pool per tracked token, set of pools to poll).
    Primary = deepest TWO-SIDED liquidity (reserve_a_usd + reserve_b_usd)
    across V1 and V2 (user rule, 2026-12-04). A pool change = new epoch:
    readings recompute from the new pool's data only (price series, trades,
    LP deltas are all primary-pool scoped), and the switch is logged."""
    tracked = set(NAMED) | {r[0] for r in c.execute("SELECT id FROM launchpad_tokens")}
    now = time.time()
    prev = {r[0]: r[1] for r in c.execute("SELECT token_id, pool_id FROM primary_pool")}
    primary = {}
    for tok in tracked:
        cands = c.execute("SELECT id, token_a, token_b, version FROM pools WHERE token_a=? OR token_b=?",
                          (tok, tok)).fetchall()
        if not cands:
            c.execute("DELETE FROM primary_pool WHERE token_id=?", (tok,)); continue
        best = None; best_score = -1.0
        for pid, a, b, ver in cands:
            p = POOL_CACHE.get(pid)
            liq, _, _ = pool_liq_usd(p, TOK_CACHE) if p else (0, 0, 0)
            if liq > best_score:
                best_score = liq; best = pid
        if best:
            if prev.get(tok) and prev[tok] != best:
                log("POOL EPOCH CHANGE %s (%s): %s -> %s (two-sided $%.0f)"
                    % (tok, NAMED.get(tok, tok), prev[tok], best, best_score))
            primary[tok] = best
            c.execute("INSERT OR REPLACE INTO primary_pool(token_id,pool_id,ts) VALUES(?,?,?)",
                      (tok, best, now))
    # drop primary pools whose token left the tracked set
    for row in c.execute("SELECT token_id FROM primary_pool").fetchall():
        if row[0] not in tracked:
            c.execute("DELETE FROM primary_pool WHERE token_id=?", (row[0],))
    c.commit()
    poll_ids = set(primary.values())
    # LP polling: primary pools only. Scoping to every pool touching a tracked
    # token would mean ~1600 pools (SAUCE/HBARX are paired with most launches),
    # infeasible for a 120s cycle on the public mirror node. Documented in README.md.
    return tracked, primary, poll_ids

# ---------------- log polling ----------------
POOL_CACHE = {}
TOK_CACHE = {}

def decode_swap(pid, lg, p):
    """Return (in_tok, in_raw, out_tok, out_raw) in pool tokenA/tokenB coords."""
    t0 = lg["topics"][0]
    if p["version"] == "v1" and t0 == T_SWAP_V1:
        w = words(lg["data"], 4)
        if len(w) < 4: return None
        a0i, a1i, a0o, a1o = w
        if a0i and not a1i:   return (p["token_a"], a0i, p["token_b"], a1o)
        if a1i and not a0i:   return (p["token_b"], a1i, p["token_a"], a0o)
        return None
    if p["version"] == "v2" and t0 == T_SWAP_V2:
        d0 = s256(int(lg["data"][2:64], 16))
        d1 = s256(int(lg["data"][2:][64:128], 16))
        if d0 < 0 < d1:       return (p["token_a"], -d0, p["token_b"], d1)
        if d1 < 0 < d0:       return (p["token_b"], -d1, p["token_a"], d0)
        return None
    return None

def decode_lp(pid, lg, p):
    """Return (type, amt0_raw, amt1_raw) or None. token0/1 = REST tokenA/tokenB."""
    t0 = lg["topics"][0]
    if p["version"] == "v1":
        if t0 == T_MINT_V1:
            w = words(lg["data"], 2)
            return ("mint", w[0], w[1]) if len(w) == 2 else None
        if t0 == T_BURN_V1:
            w = words(lg["data"], 2)
            return ("burn", w[0], w[1]) if len(w) == 2 else None
        return None
    if p["version"] == "v2":
        if t0 in (T_MINT_V2, T_BURN_V2, T_COLLECT_V2):
            w = words(lg["data"], 3)
            if len(w) < 3: return None
            t = "mint" if t0 == T_MINT_V2 else ("burn" if t0 == T_BURN_V2 else "collect")
            return (t, w[1], w[2])
    return None

def poll_pool_logs(c, pid, toks, from_ts, to_ts, cap_pages):
    p = POOL_CACHE.get(pid)
    if not p: return 0, 0, None
    n_swap = n_lp = 0
    params = {"timestamp": [f"gte:{int(from_ts)}", f"lte:{int(to_ts)}"], "limit": 100}
    pages = 0
    while pages < cap_pages:
        r = get(MIRROR + f"/contracts/{pid}/results/logs", params=params)
        if not r: return n_swap, n_lp, None
        if r.status_code != 200:
            log("pool %s logs http %s: %s" % (pid, r.status_code, r.text[:150]))
            return n_swap, n_lp, None
        d = r.json(); logs = d.get("logs", [])
        for lg in logs:
            t0 = lg["topics"][0] if lg.get("topics") else ""
            ts = float(lg["timestamp"])
            txh = lg["transaction_hash"]
            payer = None  # resolved in batch after pools (see resolve_payers)
            blk = lg.get("block_number")
            if t0 in (T_SWAP_V1, T_SWAP_V2):
                dec = decode_swap(pid, lg, p)
                if not dec: continue
                in_tok, in_raw, out_tok, out_raw = dec
                a0dec = p["ta"].get("decimals") or 0
                a1dec = p["tb"].get("decimals") or 0
                da = a0dec if in_tok == p["token_a"] else a1dec
                db_ = a0dec if out_tok == p["token_a"] else a1dec
                in_amt = in_raw / 10 ** da
                out_amt = out_raw / 10 ** db_
                tin = toks.get(in_tok, {}).get("priceUsd") or 0
                usd = in_amt * tin
                for tok in (p["token_a"], p["token_b"]):
                    if tok == in_tok: side = "sell"
                    elif tok == out_tok: side = "buy"
                    else: continue
                    try:
                        c.execute("INSERT INTO swaps(pool_id,pool_version,token_id,ts,tx_hash,block,side,"
                                  "in_token,in_amt,out_token,out_amt,usd_size,payer,source) "
                                  "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                  (pid, p["version"], tok, ts, txh, blk, side,
                                   in_tok, in_amt, out_tok, out_amt, usd, payer, "saucerswap"))
                        n_swap += 1
                    except sqlite3.IntegrityError:
                        pass
            else:
                dec = decode_lp(pid, lg, p)
                if not dec: continue
                typ, amt0_raw, amt1_raw = dec
                a0 = amt0_raw / 10 ** (p["ta"].get("decimals") or 0)
                a1 = amt1_raw / 10 ** (p["tb"].get("decimals") or 0)
                pa = toks.get(p["token_a"], {}).get("priceUsd") or 0
                pb = toks.get(p["token_b"], {}).get("priceUsd") or 0
                usd = a0 * pa + a1 * pb
                try:
                    c.execute("INSERT INTO lp_events(pool_id,pool_version,ts,tx_hash,block,type,amt0,amt1,usd_size,payer) "
                              "VALUES(?,?,?,?,?,?,?,?,?,?)",
                              (pid, p["version"], ts, txh, blk, typ, a0, a1, usd, payer))
                    n_lp += 1
                except sqlite3.IntegrityError:
                    pass
        params = next_params_from_link(d.get("links", {}).get("next"))
        pages += 1
        if not params: break
        time.sleep(0.5)
    c.commit()
    return n_swap, n_lp, to_ts

def resolve_payers(c, limit=200):
    """Top-level  (EOA) per tx: narrow timestamp window + hash match.
    Cached in tx_payers. Capped per cycle so backfills spread over runs."""
    rows = c.execute("""SELECT s.tx_hash, MIN(s.ts) AS ts FROM
        (SELECT tx_hash, ts FROM swaps UNION ALL SELECT tx_hash, ts FROM lp_events) s
        LEFT JOIN tx_payers p ON p.tx_hash = s.tx_hash
        WHERE p.tx_hash IS NULL GROUP BY s.tx_hash ORDER BY ts DESC LIMIT ?""", (limit,)).fetchall()
    if not rows: return 0
    n = 0
    for tx, ts in rows:
        payer = None
        r = get(MIRROR + "/contracts/results",
                params={"timestamp": [f"gte:{ts-3.0}", f"lte:{ts+3.0}"], "limit": 50})
        if r and r.ok:
            for res in r.json().get("results", []):
                if res.get("hash") == tx:
                    payer = res.get("from"); break
        c.execute("INSERT OR REPLACE INTO tx_payers(tx_hash,payer,ts) VALUES(?,?,?)", (tx, payer, ts))
        n += 1
        time.sleep(0.3)
    c.commit()
    # backfill stored rows
    c.execute("UPDATE swaps SET payer=(SELECT payer FROM tx_payers WHERE tx_hash=swaps.tx_hash) WHERE payer IS NULL")
    c.execute("UPDATE lp_events SET payer=(SELECT payer FROM tx_payers WHERE tx_hash=lp_events.tx_hash) WHERE payer IS NULL")
    c.commit()
    return n

def take_snapshots(c, toks):
    now = time.time()
    for row in c.execute("SELECT token_id, pool_id FROM primary_pool").fetchall():
        tok, pid = row
        p = POOL_CACHE.get(pid)
        if not p: continue
        liq, ra, rb = pool_liq_usd(p, toks)
        price = toks.get(tok, {}).get("priceUsd")
        c.execute("INSERT INTO snapshots(ts,token_id,pool_id,price_usd,liq_usd,reserve_a_usd,reserve_b_usd) "
                  "VALUES(?,?,?,?,?,?,?)", (now, tok, pid, price, liq, ra, rb))
    c.commit()

# ---------------- verdicts (Petty Larceny formulas, hubX/Petty_Larceny_Formulas.md) ----------------
# The doc states NO locked combined verdict exists (Channel R combination was
# dropped; Channel 3 final verdict = "NONE, human decides"). The `label` below
# is a transparent triage overlay built only from the doc's own locked positive
# thresholds + pre-pivot shape names. It is a hint for a human operator, not a
# final Petty Larceny verdict. All nine readings are emitted verbatim.
READINGS = ["Wake", "Current Heat", "Continuation", "Short-Term Fade", "Extension",
            "Pace Ignition", "Exhaustion", "Buy Juice", "Liquidity Deep Check"]
SUPPLY_TTL = 600.0   # mirror-node /tokens/{id} supply cache, seconds


def fetch_supplies(c, tracked):
    now = time.time()
    for tok in sorted(tracked):
        row = c.execute("SELECT ts FROM token_supply WHERE token_id=?", (tok,)).fetchone()
        if row and now - row[0] < SUPPLY_TTL:
            continue
        r = get(MIRROR + "/tokens/" + tok, tries=2)
        if r is None or not r.ok:
            continue
        d = r.json()
        try:
            units = int(d.get("total_supply")) / 10 ** int(d.get("decimals", 0))
        except Exception:
            continue
        c.execute("INSERT OR REPLACE INTO token_supply(token_id,supply_units,ts) VALUES(?,?,?)",
                  (tok, units, now))
    c.commit()


# ---------------- trust checks (Hedera Mirror Node, read-only) ----------------
# User rule (2026-12-04): flag if the supply key allows unlimited minting AND
# is held by a plain account (not known protocol contracts / stablecoin
# issuers); flag wipe/freeze/pause keys held by a plain account; flag if the
# top-10 holders own > 50% (excluding smart-contract holders; skipped for
# WHBAR and stablecoins). Missing evidence = UNRESOLVED (blocks HOT, is not
# UNTRUSTED).
TRUST_TTL = 3600.0
KNOWN_PROTOCOL_CONTRACTS = {
    "0.0.1456985": "WHBAR wrapper contract (stated: key holder for 0.0.1456986)",
    "0.0.1412503": "Stader staking contract (stated: key holder for HBARX 0.0.834116)",
    "0.0.456858": "USDC issuer (stated stablecoin)",
    "0.0.10282787": "USDT0 issuer (stated stablecoin)",
}
KNOWN_PROTOCOL_TOKENS = {"0.0.1456986", "0.0.456858", "0.0.10282787"}
HOLDERS_PAGES_CAP = 100   # 100 pages x 100 holders = 10k accounts scanned


def _pb_varint(b, i):
    r = 0; s = 0
    while True:
        x = b[i]; i += 1
        r |= (x & 0x7f) << s
        if not x & 0x80:
            return r, i
        s += 7


def _pb_parse(b, i, end):
    f = {}; n = 0
    while i < end:
        tag, i = _pb_varint(b, i)
        k, w = tag >> 3, tag & 7
        if w == 0:
            v, i = _pb_varint(b, i); f[k] = v; n += 1
        elif w == 2:
            ln, i = _pb_varint(b, i); f[k] = b[i:i + ln]; i += ln; n += 1
        elif w == 5:
            f[k] = b[i:i + 4]; i += 4; n += 1
        elif w == 1:
            f[k] = b[i:i + 8]; i += 8; n += 1
        else:
            raise ValueError("wire type %d" % w)
        if n > 32:
            raise ValueError("too many fields")
    return f


def _decode_key(x, depth=0):
    """Decode a mirror-node key into ('account'|'contract'|'keylist'|'unknown',
    [holder ids...]). The mirror's JSON gives {"key": "hex"} or
    {"_type": "KEY_LIST", "keys": [...]}; hex form is the HTS Key oneof:
    field1=KeyList(LEN), field2=Ed25519(LEN), field3=contract_id(varint),
    field4=account_id(LEN). The mirror may nest the Key one extra level."""
    if isinstance(x, dict):
        if x.get("_type") == "KEY_LIST":
            ids = []
            for s in x.get("keys") or []:
                if depth < 3:
                    _, sub = _decode_key(s, depth + 1)
                    ids += sub
            return "keylist", ids
        return _decode_key(x.get("key"), depth)
    if not isinstance(x, (bytes, bytearray)):
        if isinstance(x, str):
            try:
                x = bytes.fromhex(x)
            except ValueError:
                return "unknown", []
        else:
            return "unknown", []
    try:
        f = _pb_parse(bytes(x), 0, len(x))
    except Exception:
        return "unknown", []
    if 3 in f:
        return "contract", ["0.0.%d" % int(f[3])]
    if 4 in f:
        aid = f[4]
        if isinstance(aid, (bytes, bytearray)):
            try:
                a = _pb_parse(bytes(aid), 0, len(aid))  # AccountID { num = 1 }
                if 1 in a:
                    return "account", ["0.0.%d" % int(a[1])]
            except Exception:
                return "unknown", []
        else:
            return "account", ["0.0.%d" % int(aid)]
        return "unknown", []
    if 2 in f:  # KeyList.keys (repeated Key)
        ids = []
        for kk in (f[2] if isinstance(f[2], list) else [f[2]]):
            if depth < 3:
                _, sub = _decode_key(kk, depth + 1)
                ids += sub
        return "keylist", ids
    if 1 in f and isinstance(f[1], (bytes, bytearray)) and depth < 3:
        return _decode_key(f[1], depth + 1)  # nested Key / KeyList
    if 1 in f:
        return "keylist", []  # KeyList threshold only, no resolvable keys
    return "unknown", []


def fetch_trust(c, tracked):
    """Refresh per-token trust evidence (1h cache). Evidence only; the verdict
    writer turns it into flags/labels."""
    now = time.time()
    for tok in sorted(tracked):
        row = c.execute("SELECT ts FROM trust_checks WHERE token_id=?", (tok,)).fetchone()
        if row and now - row[0] < TRUST_TTL:
            continue
        r = get(MIRROR + "/tokens/" + tok, tries=2)
        if r is None or not r.ok:
            continue
        d = r.json()
        notes, flags = [], []
        supply_kind, supply_holder = None, None
        admin_flagged = []
        unlimited = (d.get("max_supply") in (0, "0", "0.0", None))
        if unlimited:
            notes.append("max_supply=0 (unlimited mint allowed)")
        sk = d.get("supply_key")
        if not sk:
            notes.append("supply key null (no mint authority on key)" if not unlimited
                         else "supply key null but max_supply unlimited (mint authority not key-based)")
        if sk:
            kind, ids = _decode_key(sk)
            supply_kind, supply_holder = kind, ";".join(ids) or None
            for hid in ids:
                if kind == "account" and hid not in KNOWN_PROTOCOL_CONTRACTS:
                    flags.append("supply key (unlimited mint allowed) held by plain account %s" % hid)
                elif kind == "contract" and hid in KNOWN_PROTOCOL_CONTRACTS:
                    notes.append("supply key held by %s" % KNOWN_PROTOCOL_CONTRACTS[hid])
                elif kind == "contract":
                    notes.append("supply key held by contract %s (not in known list)" % hid)
        for fname in ("freeze_key", "wipe_key", "pause_key"):
            k = d.get(fname)
            if not k:
                continue
            kind, ids = _decode_key(k)
            for hid in ids:
                if kind == "account" and hid not in KNOWN_PROTOCOL_CONTRACTS:
                    flags.append("%s held by plain account %s" % (fname, hid))
                    admin_flagged.append("%s:%s" % (fname, hid))
                elif kind == "contract":
                    notes.append("%s held by contract %s" % (fname, hid))
        top10_pct, top10_flagged, scanned, complete, hs = None, 0, 0, 0, 0.0
        if tok in KNOWN_PROTOCOL_TOKENS:
            notes.append("top-10 test skipped (WHBAR/stablecoin)")
            complete = 1
        else:
            try:
                tot_raw = int(d.get("total_supply"))
                dec = int(d.get("decimals", 0))
            except Exception:
                tot_raw = None; dec = 0
            tot = (tot_raw / 10 ** dec) if tot_raw else None
            if tot and tot > 0:
                cids = set()
                rc = get(MIRROR + "/contracts?limit=500", tries=1)
                if rc is not None and rc.ok:
                    cids = {x.get("contract_id") for x in rc.json().get("contracts", []) if x.get("contract_id")}
                    if len(cids) == 500:
                        notes.append("recent-contract list capped at 500; per-holder contract fallback used for the rest")
                # every SaucerSwap pool is a smart contract (pools table)
                cids |= {r[0] for r in c.execute("SELECT id FROM pools").fetchall()}
                # cache of per-holder contract checks (persistent)
                cached = {r[0]: (r[1] == "contract") for r in
                          c.execute("SELECT cid, kind FROM contract_ids").fetchall()}
                def is_contract(cid):
                    if cid in KNOWN_PROTOCOL_CONTRACTS or cid in cids:
                        return True
                    if cid in cached:
                        return cached[cid]
                    rr = get(MIRROR + "/contracts/" + cid, tries=2)
                    if rr is None:
                        return False  # no evidence -> count as account (conservative)
                    kind = "contract" if rr.ok else "account"
                    cached[cid] = (kind == "contract")
                    c.execute("INSERT OR REPLACE INTO contract_ids(cid,kind,ts) VALUES(?,?,?)",
                              (cid, kind, now))
                    time.sleep(0.1)
                    return kind == "contract"
                # Large-holder scan: only accounts holding > 0.1% of total
                # supply, sorted by balance desc (user rule 2026-12-04). The
                # top-10 is inside this set by construction, so the scan
                # completes without hitting the 10k-holder cap.
                thr_raw = max(1, int(tot_raw * 0.001))
                acc = {}
                base_url = MIRROR + "/tokens/%s/balances?limit=100&account.balance=gt:%d&order=desc" % (tok, thr_raw)
                url = base_url
                for _ in range(HOLDERS_PAGES_CAP):
                    rb = get(url, tries=2)
                    if rb is None or not rb.ok:
                        break
                    j = rb.json()
                    for b in j.get("balances", []):
                        a = b.get("account")
                        a = a.get("account") if isinstance(a, dict) else a
                        try:
                            bal = int(b.get("balance")) / 10 ** dec
                        except Exception:
                            continue
                        if bal <= 0:
                            continue
                        if is_contract(a):
                            hs += bal  # excluded contract balance
                        else:
                            acc[a] = acc.get(a, 0.0) + bal
                    scanned += len(j.get("balances", []))
                    nxt = j.get("links", {}).get("next")
                    if not nxt or nxt == url:
                        complete = 1
                        break
                    if not nxt.startswith("http"):
                        # mirror next links are relative (path+query)
                        from urllib.parse import urlsplit, urlunsplit
                        b2 = urlsplit(base_url)
                        l = urlsplit(nxt)
                        nxt = urlunsplit((b2.scheme, b2.netloc, b2.path, l.query, ""))
                    if nxt == url:  # empty trailing page
                        complete = 1
                        break
                    url = nxt
                    time.sleep(0.15)
                if acc and tot:
                    # share over account-held supply (total minus excluded
                    # contract balances from the large-holder set)
                    denom = tot - hs
                    if denom <= 0:
                        denom = tot
                    top10 = sorted(acc.values(), reverse=True)[:10]
                    top10_pct = 100.0 * sum(top10) / denom
                    if top10_pct > 50.0:
                        top10_flagged = 1
                        flags.append("top-10 large accounts own %.1f%% of account-held supply (excluded contract balance %.1f%% of total) (>50%%)" % (top10_pct, 100.0 * hs / tot))
                if not complete:
                    notes.append("large-holder scan capped (%d large accounts)" % scanned)
            else:
                notes.append("no usable total_supply for top-10 test")
        c.execute("INSERT OR REPLACE INTO trust_checks(token_id,ts,supply_key_kind,supply_holder,"
                  "admin_keys_flagged,top10_pct,top10_flagged,holders_scanned,holders_complete,"
                  "holders_sum,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (tok, now, supply_kind, supply_holder, ";".join(admin_flagged) or None,
                   top10_pct, top10_flagged, scanned, complete, hs, " | ".join(notes)))
    c.commit()


def _trust_of(c, tok):
    """('TRUSTED'|'UNRESOLVED'|'FAILED', reason). Evidence from trust_checks.
    top10_pct = share of the top-10 large accounts over account-held supply
    (total minus excluded large contract balances)."""
    row = c.execute("SELECT ts, supply_key_kind, supply_holder, admin_keys_flagged, top10_pct, "
                    "top10_flagged, holders_scanned, holders_complete, notes FROM trust_checks "
                    "WHERE token_id=?", (tok,)).fetchone()
    if row is None:
        return "UNRESOLVED", "no trust evidence yet"
    _, _, _, admin_flagged, top10_pct, top10_flagged, scanned, complete, notes = row
    fails = []
    if admin_flagged:
        fails.append("admin key on plain account: %s" % admin_flagged)
    if top10_flagged:
        fails.append("top-10 large accounts = %.1f%% of account-held supply" % top10_pct)
    if fails:
        return "FAILED", "; ".join(fails)
    if not complete:
        return "UNRESOLVED", "large-holder scan incomplete (%d large accounts)" % scanned
    return "TRUSTED", "supply key %s%s; no plain-account admin keys; top-10 large accounts = %s%% of account-held supply" % (
        row[2] or "none",
        (" (holder %s)" % row[3]) if row[3] else "",
        ("%.1f" % top10_pct) if top10_pct is not None else "n/a(skipped)")


def _trade_triples(c, tok, pool, now, span=2 * 24 * 3600):
    """(ts, side, usd) for the token's own primary-pool swaps, ascending.
    Doc: readings run on the current authoritative pool epoch; epochs cannot
    be stitched."""
    return [(t, s, u) for t, s, u in c.execute(
        "SELECT ts, side, usd_size FROM swaps WHERE token_id=? AND pool_id=? "
        "AND ts>=? AND usd_size>0 ORDER BY ts", (tok, pool, now - span)).fetchall()]


def _price_series(c, tok, pool, now, span=120 * 60):
    """(t, px) from the token's primary pool: snapshots ∪ trade-implied
    prices, ascending t (deduped by t)."""
    pts = {}
    for t, p in c.execute(
            "SELECT ts, price_usd FROM snapshots WHERE token_id=? AND pool_id=? "
            "AND ts>=? AND price_usd>0", (tok, pool, now - span)).fetchall():
        pts[round(t, 3)] = p
    for t, s, u, amt_in, amt_out in c.execute(
            "SELECT ts, side, usd_size, in_amt, out_amt FROM swaps "
            "WHERE token_id=? AND pool_id=? AND ts>=? AND usd_size>0",
            (tok, pool, now - span)).fetchall():
        units = amt_out if s == "buy" else amt_in
        if units and units > 0 and u / units > 0:
            pts[round(t, 3)] = u / units
    return [(t, p) for t, p in sorted(pts.items())]


def _latest_snap(c, tok, pool):
    r = c.execute("SELECT ts, price_usd, reserve_a_usd, reserve_b_usd, pool_id "
                  "FROM snapshots WHERE token_id=? AND pool_id=? AND price_usd>0 "
                  "ORDER BY ts DESC", (tok, pool)).fetchone()
    return r


def _lp_deltas(c, tok, now):
    """Net LP removal USD over 5/15/30m from lp_events of the token's primary
    pools. mint -> LPAdded, burn -> LPRemoved, collect = fee withdrawal (excluded)."""
    pids = [r[0] for r in c.execute("SELECT pool_id FROM primary_pool WHERE token_id=?", (tok,))
           .fetchall()]
    if not pids:
        return None
    out = {}
    inq = ",".join("?" * len(pids))
    for t in (5, 15, 30):
        lo = now - t * 60.0
        added = c.execute("SELECT COALESCE(SUM(usd_size),0) FROM lp_events "
                          "WHERE pool_id IN (%s) AND type='mint' AND ts>=? AND ts<?" % inq,
                          pids + [lo, now]).fetchone()[0]
        removed = c.execute("SELECT COALESCE(SUM(usd_size),0) FROM lp_events "
                            "WHERE pool_id IN (%s) AND type='burn' AND ts>=? AND ts<?" % inq,
                            pids + [lo, now]).fetchone()[0]
        out[t] = {"added": added or 0.0, "removed": removed or 0.0}
    return out


def _picker_reasons(tok, c, toks, now, snap):
    """Doc's Normal Picker gate. Returns (list of failed reasons, L)."""
    fails = []
    price = toks.get(tok, {}).get("priceUsd")
    if not price or price <= 0:
        fails.append("no usable price")
    L = 0.0
    if snap is None or not snap[2] or not snap[3]:
        fails.append("no usable primary-pool snapshot")
    else:
        L = (snap[2] or 0.0) + (snap[3] or 0.0)
        if L < 5000.0:
            fails.append("liquidity $%.0f < $5,000" % L)
    # Picker gate is token-level (doc: 24h transactions >= 100), across all
    # pools the token trades in.
    n24 = c.execute("SELECT COUNT(DISTINCT tx_hash) FROM swaps WHERE token_id=? AND ts>=?",
                    (tok, now - 86400)).fetchone()[0]
    if n24 < 100:
        fails.append("24h txs %d < 100" % n24)
    return fails, L


def _label_action(label):
    return "no-trade"


def write_verdicts(c):
    import readings
    os.makedirs(OUT_DIR, exist_ok=True)
    now = time.time()
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    tracked = [r[0] for r in c.execute("SELECT token_id FROM primary_pool")]
    verdicts = []
    for tok in tracked:
        pp = c.execute("SELECT pool_id FROM primary_pool WHERE token_id=?", (tok,)).fetchone()
        pp = pp[0] if pp else None
        snap = _latest_snap(c, tok, pp)
        fails, L = _picker_reasons(tok, c, TOK_CACHE, now, snap)
        if fails:
            continue
        price = _price_series(c, tok, pp, now)
        trades = _trade_triples(c, tok, pp, now)
        supply = c.execute("SELECT supply_units FROM token_supply WHERE token_id=?",
                           (tok,)).fetchone()
        M = None
        if supply and supply[0] and snap and snap[1]:
            M = supply[0] * snap[1]
        vol30 = c.execute("SELECT COALESCE(SUM(usd_size),0) FROM swaps "
                          "WHERE token_id=? AND pool_id=? AND ts>=?",
                          (tok, pp, now - 1800)).fetchone()[0]
        lp = _lp_deltas(c, tok, now) or {"added": {}, "removed": {}}
        res = readings.compute_all(price, trades, now, M, L, vol30, lp)
        label = res["label"]
        pos = [k for k, v in res["flags"].items() if v]
        # Label rules (user, 2026-12-04): UNTRUSTED is ONLY the trust-check
        # failure label. No positive pattern: readings UNRESOLVED -> NO_DATA,
        # readings resolved but nothing triggered -> WAIT. Never a fallback.
        n_unres = sum(1 for v in res["readings"].values() if v.get("value") == "UNRESOLVED")
        reason = res["label_reason"]
        if not pos and label == "WAIT" and n_unres:
            label = "NO_DATA"
            reason = "no positive pattern; %d/9 readings UNRESOLVED" % n_unres
        trust, treason = _trust_of(c, tok)
        if trust == "FAILED":
            label = "UNTRUSTED"
            reason = ("trust check FAILED: %s. (readings-only shape: %s; %s)"
                      % (treason, res["label"], res["label_reason"]))
        elif trust == "UNRESOLVED":
            if label == "HOT":
                reason += (" | TRUST BLOCK: shape HOT but trust checks UNRESOLVED (%s) "
                           "- treat as unconfirmed until trust evidence lands" % treason)
            else:
                reason += " | trust: %s (%s)" % (trust, treason)
        else:
            reason += " | trust: %s (%s)" % (trust, treason)
        reason += (" | shape overlay only (no locked combined verdict exists in the formula "
                   "doc; human decides). positive readings: %s"
                   % (", ".join(pos) if pos else "none"))
        # Action layer (read-only): what to actually do for this shape.
        # Additive -- never changes the label, reason, readings, or trust rule.
        import meme_actions
        a_pool = POOL_CACHE.get(pp) or {}
        if pp and a_pool.get("fee") is None:
            _pf = c.execute("SELECT fee FROM pools WHERE id=?", (pp,)).fetchone()
            if _pf:
                a_pool = dict(a_pool); a_pool["fee"] = _pf[0]
        a_snap = c.execute("SELECT ts, price_usd, reserve_a_usd, reserve_b_usd, pool_id "
                           "FROM snapshots WHERE token_id=? AND pool_id=? AND price_usd>0 "
                           "ORDER BY ts DESC LIMIT 1", (tok, pp)).fetchone()
        a_action = meme_actions.build_action(label, NAMED.get(tok, tok), tok, a_pool,
                                             TOK_CACHE, a_snap, trust, treason, c=c)
        verdicts.append({"id": "hedera-meme-" + NAMED.get(tok, tok).lower(),
                         "lane": "meme", "asset": NAMED.get(tok, tok), "chain": "hedera",
                         "label": label, "reason": reason,
                         "readings": res["readings"], "action": a_action,
                         "ts": iso})
    if not verdicts:
        verdicts.append({"id": "hedera-meme", "lane": "meme", "asset": "none",
                         "chain": "hedera", "label": "NO_DATA",
                         "reason": "No tracked token passes the doc's Normal Picker gate "
                                   "(not enough liquidity or daily trading, or no usable primary "
                                   "pool and price). Data plumbing is live; do not guess.",
                         "readings": {k: "UNRESOLVED" for k in READINGS},
                         "action": None, "ts": iso})
    # Gate numbers stay internal: readings carry them in "_detail", which goes to the log, not to verdicts.json.
    for v in verdicts:
        for rk, rv in (v.get("readings") or {}).items():
            if isinstance(rv, dict) and "_detail" in rv:
                log("detail %s %s: %s" % (v["asset"], rk, rv.pop("_detail")))
    path = os.path.join(OUT_DIR, "verdicts.json")
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(verdicts, f, indent=2)
    os.replace(tmp, path)
    log("verdicts written (%s)" % ", ".join(v["label"] + ":" + v["asset"] for v in verdicts))

# ---------------- main loop ----------------
def cycle(c, first):
    global POOL_CACHE, TOK_CACHE
    toks = ss_tokens(c)
    if not toks: log("ss tokens failed; retry next cycle"); return
    POOL_CACHE = ss_pools(c)
    if not POOL_CACHE: log("ss pools failed"); return
    TOK_CACHE = toks
    discover_launchpad(c, toks)
    tracked, primary, poll_ids = scope(c)
    log("scope: %d tracked tokens, %d primary pools, %d pools to poll"
        % (len(tracked), len(primary), len(poll_ids)))

    now = time.time()
    n_swap = n_lp = 0
    for pid in sorted(poll_ids):
        cur = st_get(c, "cursor_" + pid)
        if first and cur is None:
            from_ts = now - BACKFILL_HOURS * 3600
        elif cur:
            from_ts = min(float(cur) + 1e-6, now - 2)
        else:
            # new pool / epoch change: full 24h backfill so the 120m reading
            # packet has history in the new epoch
            log("backfilling new pool/epoch %s (24h)" % pid)
            from_ts = now - BACKFILL_HOURS * 3600
        s, l, ok = poll_pool_logs(c, pid, toks, from_ts, now - 2,
                                  MAX_PAGES_BACKFILL if (first or cur is None) else MAX_PAGES_NORMAL)
        n_swap += s; n_lp += l
        if ok is not None:
            st_set(c, "cursor_" + pid, now - 2)
            c.commit()
        time.sleep(0.4)

    np = resolve_payers(c)
    if np: log("payers resolved: +%d" % np)
    take_snapshots(c, toks)
    fetch_supplies(c, set(tracked))
    fetch_trust(c, set(tracked))
    write_verdicts(c)
    log("cycle done: +%d swaps +%d lp_events" % (n_swap, n_lp))

def main():
    max_cycles = None
    if "--cycles" in sys.argv:
        max_cycles = int(sys.argv[sys.argv.index("--cycles") + 1])
    log("meme-hedera poller starting (max_cycles=%s)" % max_cycles)
    c = db()
    first = st_get(c, "initialized") is None
    n = 0
    while max_cycles is None or n < max_cycles:
        try:
            cycle(c, first)
            first = False
            st_set(c, "initialized", "1")
            c.commit()
        except Exception as e:
            log("cycle error: %r" % e)
        n += 1
        if n == max_cycles: break
        time.sleep(POLL_SECS)
    log("meme-hedera poller stopped (after %d cycles)" % n)

if __name__ == "__main__":
    main()
