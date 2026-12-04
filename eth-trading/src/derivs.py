"""DERIVATIVES (every 5 min): Hyperliquid funding / open interest / mark for top-20 tokens that have a perp.
Also stores ETH and BTC (used as USD references by the RPC fallback)."""
import logging, time
from common import HL_URL, WBTC, WETH, kv_set, now_iso, post_json, record_error

log = logging.getLogger("derivs")
ALIASES = {"WETH": "ETH", "WBTC": "BTC"}   # LSTs / other wrapped BTC deliberately NOT mapped


def map_coin(symbol, coins):
    """Return (coin, size_mult). Hyperliquid lists some memecoins as k<SYM> = 1000 units."""
    s = (symbol or "").upper()
    s = ALIASES.get(s, s)
    if s in coins:
        return s, 1
    if "k" + s in coins:
        return "k" + s, 1000
    return None, None


def run(conn):
    try:
        meta, ctxs = post_json("hyperliquid", HL_URL, {"type": "metaAndAssetCtxs"})
    except Exception as e:
        record_error(conn, "derivs", "hyperliquid", e)
        return
    poll = int(time.time())
    ts = now_iso()
    coins = {}
    for u, c in zip(meta["universe"], ctxs):
        if not u.get("isDelisted"):
            coins[u["name"]] = (u, c)
    wanted = {}   # coin -> (token, symbol, mult)
    for r in conn.execute("SELECT token, symbol FROM pool_epochs WHERE end_ts IS NULL"):
        coin, mult = map_coin(r["symbol"], coins)
        if coin:
            wanted.setdefault(coin, (r["token"], r["symbol"], mult))
    wanted.setdefault("ETH", (WETH, "WETH", 1))
    wanted.setdefault("BTC", (WBTC, "WBTC", 1))
    conn.execute("BEGIN")
    for coin, (token, sym, mult) in wanted.items():
        u, c = coins[coin]
        fl = lambda k: float(c[k]) if c.get(k) not in (None, "") else None
        conn.execute("INSERT OR REPLACE INTO perp_ctx VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (poll, coin, token, sym, mult, fl("funding"), fl("openInterest"), fl("markPx"), fl("oraclePx"),
                      fl("premium"), fl("dayNtlVlm"), u.get("maxLeverage"), "hyperliquid:metaAndAssetCtxs", ts))
    conn.execute("COMMIT")
    kv_set(conn, "btc_usd", float(coins["BTC"][1]["markPx"]), "hyperliquid")
    kv_set(conn, "hl_eth_usd", float(coins["ETH"][1]["markPx"]), "hyperliquid")
    log.info("stored %d perp contexts", len(wanted))
