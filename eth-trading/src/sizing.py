"""THIN-POOL SIZING: largest buy (USD) whose estimated price impact stays under 2%, from read-only on-chain quotes.

For each thin pool a ladder of buy sizes (quote -> token) is quoted in one Multicall3 eth_call batch against the venue's
own quoter (Uniswap V2 Router getAmountsOut, Uniswap QuoterV2, PancakeSwap QuoterV2, Uniswap V4Quoter). Price impact of
size x = 1 - (out(x)/x) / (out($1)/$1): the $1 quote is the marginal price, so the pool fee cancels out (it is
proportional), including v4 dynamic fees. The max size is interpolated (log scale) between the last rung under 2% and the
first rung at or over it. Quotes simulate the real pool code, so tick crossings and hook logic are included."""
import logging, math, time
from chain import NATIVE, multicall, pad_addr, pad_int, word
from chain import quote_usd_now
from common import kv_get, kv_set

log = logging.getLogger("sizing")
UNI_V2_ROUTER = "0x7a250d5630b4cf539739df2c5dacb4c659f2488d"
UNI_QUOTER_V2 = "0x61ffe014ba17989e743c5f6cb21bf9697530b21e"
PCS_QUOTER_V2 = "0xb048bbc1ee6b733fffcfb9e9cef7375518e25997"
V4_QUOTER = "0x52f0e24d1c21c8a0cb1e5a5dd6198556bd9e1203"
S_V2 = "0xd06ca61f"         # getAmountsOut(uint256,address[])
S_V3 = "0xc6a5026a"         # quoteExactInputSingle((address,address,uint256,uint24,uint160))
S_V4 = "0xaa9d21cb"         # quoteExactInputSingle(((address,address,uint24,int24,address),bool,uint128,bytes))
REF_USD = 1.0
RUNGS_USD = [5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]
MAX_IMPACT = 0.02
THIN_USD = 100_000          # pools under this get the thin-pool warning
TTL = 600                   # re-quote each thin pool at most every 10 minutes
CHUNK = 30                  # quotes per eth_call (keeps gas well under public-RPC eth_call caps)
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"


def _calldata(ep, amount_in):
    q, t = ep["quote_token"], ep["token"]
    proto = ep["protocol"]
    if proto == "v2":
        return UNI_V2_ROUTER, S_V2 + pad_int(amount_in) + pad_int(64) + pad_int(2) + pad_addr(q) + pad_addr(t)
    if proto in ("v3", "pcs_v3"):
        quoter = UNI_QUOTER_V2 if proto == "v3" else PCS_QUOTER_V2
        return quoter, S_V3 + pad_addr(q) + pad_addr(t) + pad_int(amount_in) + pad_int(ep["fee"]) + pad_int(0)
    if proto == "v4":
        c0, c1 = (q, t) if not ep["token_is0"] else (t, q)
        body = (pad_addr(c0) + pad_addr(c1) + pad_int(ep["fee"]) + pad_int(ep["tick_spacing"] % (1 << 256)) +
                pad_addr(ep["hooks"]) + pad_int(int(not ep["token_is0"])) + pad_int(amount_in) + pad_int(8 * 32) + pad_int(0))
        return V4_QUOTER, S_V4 + pad_int(32) + body
    return None, None


def _out(ep, ok_data):
    ok, d = ok_data
    if not ok or len(d) < 66:
        return None
    if ep["protocol"] == "v2":
        return word(d, 3) if len(d) >= 2 + 64 * 4 else None     # amounts[1]
    return word(d, 0)


def _fmt(x):
    if x >= 1e6:
        return f"${x / 1e6:.1f}M"
    if x >= 1e3:
        return f"${x / 1e3:.1f}k".replace(".0k", "k")
    return f"${x:,.0f}"


def _round2(x):
    if x <= 0:
        return x
    p = 10 ** (math.floor(math.log10(x)) - 1)
    return math.floor(x / p) * p


def compute(conn, eps):
    """eps: thin epochs (with fee/tick_spacing/hooks). Returns {epoch_id: result}; results cached in kv for TTL."""
    now = int(time.time())
    out, todo = {}, []
    for ep in eps:
        c = kv_get(conn, f"size:{ep['epoch_id']}")
        if c and now - c.get("ts", 0) < TTL:
            out[ep["epoch_id"]] = c
        else:
            todo.append(ep)
    calls, keys = [], []
    for ep in todo:
        qusd = quote_usd_now(conn, ep["quote_token"])
        if not qusd or ep["quote_decimals"] is None or (ep["protocol"] != "v2" and ep.get("fee") is None):
            out[ep["epoch_id"]] = {"status": "UNRESOLVED", "why": "no quote price or pool fee", "ts": now}
            continue
        for usd in [REF_USD] + RUNGS_USD:
            amt = int(usd / qusd * 10 ** ep["quote_decimals"])
            to, data = _calldata(ep, amt)
            if not to or amt <= 0:
                continue
            calls.append((to, data))
            keys.append((ep["epoch_id"], usd, amt))
    res = multicall(calls, chunk=CHUNK) if calls else []
    quotes = {}
    for (eid, usd, amt), r in zip(keys, res):
        quotes.setdefault(eid, {})[usd] = (amt, r)
    for ep in todo:
        eid = ep["epoch_id"]
        if eid in out:
            continue
        q = quotes.get(eid, {})
        ref = q.get(REF_USD)
        o_ref = _out(ep, ref[1]) if ref else None
        if not o_ref:
            out[eid] = {"status": "UNRESOLVED", "why": "reference $1 quote failed", "ts": now}
            kv_set(conn, f"size:{eid}", out[eid], "sizing")
            continue
        rate_ref = o_ref / ref[0]
        ladder, last_ok, first_bad = [], None, None
        for usd in RUNGS_USD:
            if usd not in q:
                continue
            amt, r = q[usd]
            o = _out(ep, r)
            imp = None if not o else 1 - (o / amt) / rate_ref
            ladder.append([usd, imp])
            if imp is None or imp >= MAX_IMPACT:
                first_bad = (usd, imp if imp is not None else 1.0)
                break
            last_ok = (usd, imp)
        if last_ok and first_bad:
            (x1, i1), (x2, i2) = last_ok, first_bad
            frac = (MAX_IMPACT - i1) / (i2 - i1) if i2 > i1 else 0
            mx = x1 * (x2 / x1) ** max(0.0, min(1.0, frac))
            note = None
        elif first_bad:                     # even the smallest rung moves the price >= 2%
            mx, note = RUNGS_USD[0] * MAX_IMPACT / max(first_bad[1], MAX_IMPACT), "below smallest rung (linear estimate)"
        else:
            mx, note = RUNGS_USD[-1], f"at least {_fmt(RUNGS_USD[-1])} (largest rung tested)"
        out[eid] = {"status": "OK", "max_buy_usd_2pct": _round2(mx), "ladder": ladder, "note": note,
                    "basis": {"v2": "UniswapV2Router02.getAmountsOut", "v3": "Uniswap QuoterV2", "pcs_v3": "PancakeSwap QuoterV2",
                              "v4": "Uniswap V4Quoter"}[ep["protocol"]] + " (on-chain eth_call, $1 marginal reference)",
                    "ts": now}
        kv_set(conn, f"size:{eid}", out[eid], "sizing")
    if todo:
        log.info("sizing: quoted %d thin pools (%d eth_call quotes)", len(todo), len(calls))
    return out


def warning(L, s):
    """'thin pool: keep buys under ~$80; larger buys move the price' (or UNRESOLVED). Pool size and the impact limit stay
    in readings.thin_pool (data fields), not in the reason text."""
    if s.get("status") != "OK":
        return "thin pool: safe buy size UNRESOLVED (the pool could not be quoted)"
    return f"thin pool: keep buys under ~{_fmt(s['max_buy_usd_2pct'])}; larger buys move the price"
