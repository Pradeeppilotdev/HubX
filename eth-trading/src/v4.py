"""UNISWAP V4 on Ethereum mainnet: one singleton PoolManager; pools are identified by PoolId =
keccak256(abi.encode(currency0, currency1, fee, tickSpacing, hooks)).

- Pool discovery: on-chain Initialize events (the official v4 subgraph reports indexing errors and refuses entity queries).
  Indexed incrementally into v4_pools; only pools with an approved quote side (native ETH, WETH, USDC, USDT, DAI).
- Pool authority: PoolId recomputed from the key must equal the Initialize id, and the canonical StateView must return
  live state for it from the canonical PoolManager.
- Reserves: there is no per-pool token balance in a singleton, so reserves are the position principal computed from the
  pool's full tick map (StateView getTickBitmap + getTickLiquidity) at the current price. Fail-closed check: the walked
  liquidity at the current tick must equal getLiquidity() exactly, otherwise reserves stay UNRESOLVED.
- Swap event amounts are the SWAPPER's deltas (negative = paid into the pool): verified against receipt transfers.
- Hooks: any non-zero hooks address is an unknown custom hook (no allowlist). Such pools are tracked but flagged
  "custom hook" and never trusted."""
import json, logging, math, time
from common import _rpc1, get_logs, kv_get, kv_set, now_iso, rpc, SourceError, WETH
from chain import multicall, pad_addr, pad_int, word, signed
from keccak import k, keccak256

log = logging.getLogger("v4")
POOL_MANAGER = "0x000000000004444c5dc75cb358380d2e3de08a90"
STATE_VIEW = "0x7ffe42c4a5deea5b0fec41c94c136cf115597227"
NATIVE = "0x" + "0" * 40
DEPLOY_BLOCK = 21_688_000
T_SWAP = k("Swap(bytes32,address,int128,int128,uint160,uint128,int24,uint24)")
T_MODIFY = k("ModifyLiquidity(bytes32,address,int24,int24,int256,bytes32)")
T_INIT = k("Initialize(bytes32,address,address,uint24,int24,address,uint160,int24)")
S_SLOT0, S_LIQ = "0xc815641c", "0xfa6793d5"
S_BITMAP, S_TICKLIQ = "0x1c7ccb4c", "0xcaedab54"
MIN_TICK, MAX_TICK = -887272, 887272
MAX_WORDS = 8000                  # tickSpacing 1 needs ~6,900 bitmap words; beyond this reserves stay UNRESOLVED
DYNAMIC_FEE = 0x800000
# Tick maps are stored in v4_tickmaps with the block they were read at. A stored map is reused while no ModifyLiquidity
# event for the pool exists after that block (checked with one topic-filtered getLogs per 20 pools); tracked pools are
# also marked dirty the moment tracking ingests a ModifyLiquidity.
_dirty = set()


def is_hooked(hooks):
    return bool(hooks) and int(hooks, 16) != 0


def pool_id(c0, c1, fee, tick_spacing, hooks):
    enc = bytes.fromhex(pad_addr(c0) + pad_addr(c1) + pad_int(fee) + pad_int(tick_spacing % (1 << 256)) + pad_addr(hooks))
    return "0x" + keccak256(enc).hex()


# ---------------- discovery: Initialize index ----------------
def _logs_wide(frm, to):
    """Initialize logs over a wide range: Tenderly serves large spans for a single topic (capped at 10k results),
    so the span adapts; other endpoints fall back to the generic chunked get_logs."""
    out, span, cur = [], 200_000, frm
    while cur <= to:
        end = min(to, cur + span - 1)
        try:
            out += _rpc1("tenderly", "eth_getLogs", [{"address": POOL_MANAGER, "topics": [T_INIT],
                                                      "fromBlock": hex(cur), "toBlock": hex(end)}], retries=2)
            cur = end + 1
            span = min(500_000, span * 2)
        except SourceError as e:
            if span > 2000 and "more than" in str(e):
                span //= 4
                continue
            got, _ = get_logs([POOL_MANAGER], [T_INIT], cur, end, archive=True)
            out += got
            cur = end + 1
    return out


def index(conn, quotes):
    """Incremental v4 pool index. quotes: approved quote addresses (NATIVE included)."""
    head = int(rpc("eth_blockNumber", [])[0], 16) - 2
    start = (kv_get(conn, "v4_index_block") or DEPLOY_BLOCK - 1) + 1
    if start > head:
        return 0
    t0 = time.time()
    logs = _logs_wide(start, head)
    qs = set(quotes)
    ts = now_iso()
    n = 0
    conn.execute("BEGIN")
    for l in logs:
        c0, c1 = "0x" + l["topics"][2][-40:], "0x" + l["topics"][3][-40:]
        if c0 not in qs and c1 not in qs:
            continue
        d = l["data"]
        fee, tsp, hooks = word(d, 0), signed(word(d, 1)), "0x" + d[2 + 128 + 24: 2 + 192]
        pid = l["topics"][1]
        ok = pool_id(c0, c1, fee, tsp, hooks) == pid          # authority: id must hash from its own key
        conn.execute("INSERT OR IGNORE INTO v4_pools VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                     (pid, c0, c1, fee, tsp, hooks, int(l["blockNumber"], 16), l["transactionHash"], int(ok),
                      "rpc:getLogs:PoolManager.Initialize", ts))
        n += 1
    kv_set(conn, "v4_index_block", head, "rpc")
    conn.execute("COMMIT")
    log.info("v4 index: %d Initialize logs, %d with an approved quote, blocks %d-%d, %.0fs", len(logs), n, start, head,
             time.time() - t0)
    return n


def pools_for(conn, tokens, quotes):
    """v4 pools pairing a candidate token with an approved quote. WETH/native-ETH pairs are excluded (same asset)."""
    tk, qs = list(tokens), list(quotes)
    if not tk:
        return []
    out = []
    for i in range(0, len(tk), 400):
        ch = tk[i:i + 400]
        ph, pq = ",".join("?" * len(ch)), ",".join("?" * len(qs))
        for r in conn.execute(f"""SELECT * FROM v4_pools WHERE id_ok=1 AND ((currency0 IN ({ph}) AND currency1 IN ({pq}))
                                  OR (currency1 IN ({ph}) AND currency0 IN ({pq})))""", ch + qs + ch + qs):
            r = dict(r)
            token_is0 = int(r["currency0"] in ch and r["currency1"] in qs)
            token, quote = (r["currency0"], r["currency1"]) if token_is0 else (r["currency1"], r["currency0"])
            if token == WETH and quote == NATIVE:
                continue
            out.append(dict(pool=r["pool_id"], token=token, quote=quote, token_is0=token_is0, fee=r["fee"],
                            tick_spacing=r["tick_spacing"], hooks=r["hooks"], created_block=r["created_block"],
                            currency0=r["currency0"], currency1=r["currency1"]))
    return out


# ---------------- live state ----------------
def state(ids, block="latest"):
    """{pool_id: {sqrtP, tick, lp_fee, L}} from StateView (canonical PoolManager). sqrtP 0 = not initialised."""
    ids = list(ids)
    calls = []
    for pid in ids:
        calls += [(STATE_VIEW, S_SLOT0 + pid[2:]), (STATE_VIEW, S_LIQ + pid[2:])]
    res = multicall(calls, block=block) if calls else []
    out = {}
    for i, pid in enumerate(ids):
        (ok0, d0), (ok1, d1) = res[2 * i], res[2 * i + 1]
        if not ok0 or not ok1 or len(d0) < 2 + 64 * 4:
            out[pid] = None
            continue
        sp = word(d0, 0)
        out[pid] = None if sp == 0 else dict(sqrtP=sp, tick=signed(word(d0, 1)), lp_fee=word(d0, 3), L=word(d1, 0))
    return out


def _fetch_tickmaps(conn, pools, block):
    """pools: [(pool_id, tick_spacing)] -> {pool_id: [(tick, liquidityNet)] or None (too large / failed)}, read at `block`."""
    out, plan = {}, []
    for pid, tsp in pools:
        if not tsp or tsp <= 0:
            out[pid] = None
            continue
        wmin, wmax = (MIN_TICK // tsp) >> 8, (MAX_TICK // tsp) >> 8
        if wmax - wmin + 1 > MAX_WORDS:
            out[pid] = None
            continue
        plan.append((pid, tsp, wmin, wmax))
    calls, keys = [], []
    for pid, tsp, wmin, wmax in plan:
        for w in range(wmin, wmax + 1):
            calls.append((STATE_VIEW, S_BITMAP + pid[2:] + pad_int(w % (1 << 256))))
            keys.append((pid, tsp, w))
    res = multicall(calls, chunk=1000, block=hex(block)) if calls else []
    ticks = {pid: [] for pid, *_ in plan}
    failed = set()
    for (pid, tsp, w), (ok, d) in zip(keys, res):
        if not ok:
            failed.add(pid)
            continue
        bm = word(d, 0)
        while bm:
            b = (bm & -bm).bit_length() - 1
            ticks[pid].append((w * 256 + b) * tsp)
            bm &= bm - 1
    calls, keys = [], []
    for pid, tl in ticks.items():
        for t in tl:
            calls.append((STATE_VIEW, S_TICKLIQ + pid[2:] + pad_int(t % (1 << 256))))
            keys.append((pid, t))
    res = multicall(calls, chunk=1000, block=hex(block)) if calls else []
    nets = {pid: [] for pid in ticks}
    for (pid, t), (ok, d) in zip(keys, res):
        if not ok:
            failed.add(pid)
            continue
        nets[pid].append((t, signed(word(d, 1))))
    ts = now_iso()
    for pid in ticks:
        if pid in failed:
            out[pid] = None
            continue
        out[pid] = sorted(nets[pid])
        conn.execute("INSERT OR REPLACE INTO v4_tickmaps VALUES(?,?,?,?,?)",
                     (pid, block, json.dumps(out[pid]), "rpc:StateView(getTickBitmap,getTickLiquidity)", ts))
        _dirty.discard(pid)
    return out


def mark_dirty(pid):
    _dirty.add(pid)


def tickmaps(conn, pools):
    """Stored tick maps, refetched only for pools with a ModifyLiquidity after the stored block (or marked dirty)."""
    if not pools:
        return {}
    head = int(rpc("eth_blockNumber", [])[0], 16) - 2
    stored = {}
    ids = [pid for pid, _ in pools]
    for i in range(0, len(ids), 500):
        ch = ids[i:i + 500]
        for r in conn.execute(f"SELECT pool_id, block, ticks FROM v4_tickmaps WHERE pool_id IN ({','.join('?' * len(ch))})", ch):
            stored[r[0]] = (r[1], r[2])
    changed = {pid for pid in ids if pid in _dirty or pid not in stored}
    check = [pid for pid in ids if pid not in changed]
    if check:
        lo = min(stored[pid][0] for pid in check) + 1
        if lo <= head:
            try:
                for i in range(0, len(check), 20):
                    logs, _ = get_logs([POOL_MANAGER], [[T_MODIFY], check[i:i + 20]], lo, head, archive=head - lo > 100)
                    for l in logs:
                        pid = l["topics"][1]
                        if int(l["blockNumber"], 16) > stored[pid][0]:
                            changed.add(pid)
            except Exception as e:
                log.warning("v4 tick-map change check failed, refetching all: %s", e)
                changed |= set(check)
    need = [(pid, tsp) for pid, tsp in pools if pid in changed]
    got = _fetch_tickmaps(conn, need, head) if need else {}
    out = {}
    for pid, _ in pools:
        if pid in got:
            out[pid] = got[pid]
        elif pid in stored:
            out[pid] = [tuple(x) for x in json.loads(stored[pid][1])]
        else:
            out[pid] = None
    return out, head


def _sqrt_at(t):
    return 1.0001 ** (t / 2)


def amounts_for(L, sa, sb, s):
    """Token amounts (raw units) of liquidity L between sqrt prices sa < sb at current sqrt price s."""
    if s <= sa:
        return L * (1 / sa - 1 / sb), 0.0
    if s >= sb:
        return 0.0, L * (sb - sa)
    return L * (1 / s - 1 / sb), L * (s - sa)


def reserves(ticks, st):
    """Position principal (raw amount0, amount1) from the tick map, or None when the map doesn't reproduce
    the live in-range liquidity exactly (fail closed)."""
    if ticks is None or st is None:
        return None
    s = st["sqrtP"] / 2 ** 96
    a0 = a1 = 0.0
    L, Lcur = 0, 0 if not ticks or st["tick"] < ticks[0][0] else None
    for i, (t, net) in enumerate(ticks):
        L += net
        if i + 1 < len(ticks):
            t2 = ticks[i + 1][0]
            if L > 0:
                x0, x1 = amounts_for(L, _sqrt_at(t), _sqrt_at(t2), s)
                a0 += x0
                a1 += x1
            if t <= st["tick"] < t2:
                Lcur = L
        elif st["tick"] >= t:
            Lcur = L
    if L != 0 or Lcur != st["L"]:
        return None
    return a0, a1


def lp_amounts(delta, tl, tu, sqrtP_x96):
    """Token amounts (raw) moved by a ModifyLiquidity of |delta| between ticks tl..tu at the given price."""
    return amounts_for(abs(delta), _sqrt_at(tl), _sqrt_at(tu), sqrtP_x96 / 2 ** 96)


def pool_state(pools, conn=None):
    """Same output as chain.pool_state for v4 pools: {pool: {price_quote, token_bal, quote_bal, L, hooks...}}.
    Reserves are computed from the tick map (as of block B) and slot0/liquidity read at the same block B, so the
    fail-closed liquidity check compares like with like."""
    if conn is None:
        from common import db
        conn = db()
    tm, blk = tickmaps(conn, [(p["pool"], p["tick_spacing"]) for p in pools])
    st = state([p["pool"] for p in pools], block=hex(blk) if pools else "latest")
    out = {}
    for p in pools:
        s = st.get(p["pool"])
        td, qd = p["token_decimals"], p["quote_decimals"]
        if not s:
            out[p["pool"]] = {"price_quote": None, "token_bal": None, "quote_bal": None, "reserve_basis": "no state"}
            continue
        p01 = (s["sqrtP"] / 2 ** 96) ** 2 * 10 ** ((td if p["token_is0"] else qd) - (qd if p["token_is0"] else td))
        price = p01 if p["token_is0"] else (1 / p01 if p01 else None)
        r = reserves(tm.get(p["pool"]), s)
        tb = qb = None
        if r is not None:
            raw_t, raw_q = (r[0], r[1]) if p["token_is0"] else (r[1], r[0])
            tb, qb = raw_t / 10 ** td, raw_q / 10 ** qd
        out[p["pool"]] = {"price_quote": price, "token_bal": tb, "quote_bal": qb, "active_L": s["L"],
                          "reserve_basis": "v4 tick-map principal" if r is not None else "UNRESOLVED (tick map check failed)"}
    return out


def virtual_quote_depth(p, s):
    """Cheap pre-filter only: in-range virtual quote reserve (raw quote units) from active liquidity."""
    if not s or not s["L"]:
        return 0.0
    sp = s["sqrtP"] / 2 ** 96
    return s["L"] * sp if p["token_is0"] else s["L"] / sp
