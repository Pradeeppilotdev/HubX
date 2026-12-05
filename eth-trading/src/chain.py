"""On-chain helpers: Multicall3, ABI word decoding, factory constants, live pool state (price + reserves)."""
from common import rpc, WETH, WBTC, STABLES

MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
USDT = "0xdac17f958d2ee523a2206206994597c13d831ec7"
DAI = "0x6b175474e89094c44da98b954eedeac495271d0f"
APPROVED_QUOTES = [WETH, USDC, USDT, DAI]          # spec: WETH first, then USDC/USDT/DAI
NATIVE = "0x" + "0" * 40                           # Uniswap v4 native ETH currency (priced as WETH)
V4_QUOTES = [NATIVE] + APPROVED_QUOTES

VENUES = {   # approved factories only
    "uni_v2": {"factory": "0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f", "fees": [None]},
    "uni_v3": {"factory": "0x1f98431c8ad98523631ae4a59f267346ea31f984", "fees": [100, 500, 3000, 10000]},
    "pcs_v3": {"factory": "0x0bfbcf9fa4f9c56b0f40a671ad40e0805a091865", "fees": [100, 500, 2500, 10000]},
}
PROTO_OF = {"uni_v2": "v2", "uni_v3": "v3", "pcs_v3": "pcs_v3", "uni_v4": "v4"}   # value stored in pool_epochs.protocol

SEL = {
    "getPair": "0xe6a43905", "getPool": "0x1698ee82", "balanceOf": "0x70a08231", "decimals": "0x313ce567",
    "symbol": "0x95d89b41", "slot0": "0x3850c7bd", "getReserves": "0x0902f1ac", "token0": "0x0dfe1681",
    "factory": "0xc45a0155", "liquidity": "0x1a686502",
}
# Event topics (verified against real receipts, see REPORT.md)
T_PAIR_CREATED = "0x0d3648bd0f6ba80134a33ba9275ac585d9d315f0ad8355cddefde31afa28d0e9"   # UniswapV2Factory
T_POOL_CREATED = "0x783cca1c0412dd0d695e784568c96da2e9c22ff989357a2e8b1d9b2b4e6b7118"   # UniV3 / PancakeV3 factory


def pad_addr(a):
    return a.lower()[2:].rjust(64, "0")


def pad_int(n):
    return hex(n)[2:].rjust(64, "0")


def word(data, i):
    return int(data[2 + 64 * i: 2 + 64 * (i + 1)], 16)


def signed(v, bits=256):
    return v - (1 << bits) if v >= (1 << (bits - 1)) else v


def addr_of(hex64):
    return "0x" + hex64[-40:].lower()


def _enc_agg3(calls):
    n = len(calls)
    head = "0x82ad56cb" + pad_int(32) + pad_int(n)
    offs, bodies, cur = [], [], 32 * n
    for to, data in calls:
        d = data[2:]
        padded = d + "0" * ((64 - len(d) % 64) % 64)
        body = pad_addr(to) + pad_int(1) + pad_int(96) + pad_int(len(d) // 2) + padded   # allowFailure = true
        offs.append(pad_int(cur))
        bodies.append(body)
        cur += len(body) // 2
    return head + "".join(offs) + "".join(bodies)


def _dec_agg3(res):
    b = res[2:]
    w = lambda pos: int(b[pos * 2: pos * 2 + 64], 16)
    arr = w(0)
    n = w(arr)
    out = []
    for i in range(n):
        el = arr + 32 + w(arr + 32 + 32 * i)
        ok = w(el) == 1
        dpos = el + w(el + 32)
        ln = w(dpos)
        out.append((ok, "0x" + b[(dpos + 32) * 2: (dpos + 32 + ln) * 2]))
    return out


ROTATIONS = [["publicnode", "tenderly", "blockpi", "drpc"], ["tenderly", "publicnode", "blockpi", "drpc"]]


def multicall(calls, chunk=400, block="latest"):
    """calls: [(to, calldata)] -> [(ok, returndata_hex)] in order."""
    out = []
    for n, i in enumerate(range(0, len(calls), chunk)):
        order = ROTATIONS[n % len(ROTATIONS)]          # spread big batches over two endpoints' budgets
        res, _ = rpc("eth_call", [{"to": MULTICALL3, "data": _enc_agg3(calls[i:i + chunk])}, block], order=order)
        out += _dec_agg3(res)
    return out


def u(ok_data, i=0):
    ok, d = ok_data
    if not ok or len(d) < 2 + 64 * (i + 1):
        return None
    return word(d, i)


def decode_symbol(ok_data):
    ok, d = ok_data
    if not ok or len(d) < 66:
        return None
    try:
        if len(d) == 66:                       # bytes32 symbol (e.g. MKR)
            return bytes.fromhex(d[2:]).rstrip(b"\0").decode("utf-8", "replace")
        ln = word(d, 1)
        return bytes.fromhex(d[2 + 128: 2 + 128 + ln * 2]).decode("utf-8", "replace")
    except Exception:
        return None


def token_meta(tokens):
    """decimals + symbol for many tokens in one multicall."""
    calls = []
    for t in tokens:
        calls += [(t, SEL["decimals"]), (t, SEL["symbol"])]
    res = multicall(calls)
    return {t: {"decimals": u(res[2 * i]), "symbol": decode_symbol(res[2 * i + 1])} for i, t in enumerate(tokens)}


def pool_state(pools, conn=None):
    """pools: list of dicts with pool, protocol, token, quote, token_is0, token_decimals, quote_decimals.
    Returns {pool: {price_quote, token_bal, quote_bal}} from slot0/getReserves + balanceOf (live chain state).
    Uniswap v4 pools (singleton PoolManager) are handled by v4.pool_state."""
    v4p = [p for p in pools if p["protocol"] == "v4"]
    pools = [p for p in pools if p["protocol"] != "v4"]
    v4out = {}
    if v4p:
        import v4
        v4out = v4.pool_state(v4p, conn)
    calls = []
    for p in pools:
        calls.append((p["pool"], SEL["getReserves"] if p["protocol"] == "v2" else SEL["slot0"]))
        calls.append((p["token"], SEL["balanceOf"] + pad_addr(p["pool"])))
        calls.append((p["quote"], SEL["balanceOf"] + pad_addr(p["pool"])))
    res = multicall(calls)
    out = {}
    for i, p in enumerate(pools):
        r0, rt, rq = res[3 * i], res[3 * i + 1], res[3 * i + 2]
        td, qd = p["token_decimals"], p["quote_decimals"]
        tb, qb = u(rt), u(rq)
        price = None
        if p["protocol"] == "v2":
            a, b = u(r0, 0), u(r0, 1)
            if a and b:
                rt_, rq_ = (a, b) if p["token_is0"] else (b, a)
                price = (rq_ / 10 ** qd) / (rt_ / 10 ** td)
        else:
            sp = u(r0, 0)
            if sp:
                p01 = (sp / 2 ** 96) ** 2 * 10 ** ((td if p["token_is0"] else qd) - (qd if p["token_is0"] else td))
                price = p01 if p["token_is0"] else (1 / p01 if p01 else None)   # quote per token
        out[p["pool"]] = {"price_quote": price,
                          "token_bal": tb / 10 ** td if tb is not None else None,
                          "quote_bal": qb / 10 ** qd if qb is not None else None}
    out.update(v4out)
    return out


def quote_usd_now(conn, quote):
    """USD price of a quote asset: stables $1 (documented), WETH from Hyperliquid ETH mark (fresh <15 min)."""
    if quote in STABLES:
        return 1.0
    if quote in (WETH, NATIVE):
        r = conn.execute("SELECT v FROM kv WHERE k='hl_eth_usd' AND ts > strftime('%Y-%m-%dT%H:%M:%fZ','now','-15 minutes')").fetchone()
        if r:
            return float(r["v"])
        r = conn.execute("SELECT v FROM kv WHERE k='eth_usd' AND ts > strftime('%Y-%m-%dT%H:%M:%fZ','now','-15 minutes')").fetchone()
        return float(r["v"]) if r else None
    if quote == WBTC:
        r = conn.execute("SELECT v FROM kv WHERE k='btc_usd' AND ts > strftime('%Y-%m-%dT%H:%M:%fZ','now','-15 minutes')").fetchone()
        return float(r["v"]) if r else None
    return None
