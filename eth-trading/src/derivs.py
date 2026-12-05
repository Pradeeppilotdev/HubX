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
    for r in conn.execute("SELECT token, symbol FROM pool_epochs WHERE end_ts IS NULL"):   # pot + majors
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
    from common import kv_get
    if time.time() - (kv_get(conn, "hl_backfill_ts") or 0) > 3600:
        backfill(conn, list(wanted))
        kv_set(conn, "hl_backfill_ts", time.time(), "derivs")


# ---------------- history backfill (read-only Hyperliquid info endpoints) ----------------
def backfill(conn, coins):
    """7 days of hourly funding (for the z-score) + 26h of 1h candles (price vs 24h ago). Refreshed hourly."""
    now_ms = int(time.time() * 1000)
    ts = now_iso()
    for coin in coins:
        last = conn.execute("SELECT max(time_ms) FROM funding_hist WHERE coin=?", (coin,)).fetchone()[0]
        start = max(last + 1 if last else 0, now_ms - 7 * 86400 * 1000)
        try:
            rows = post_json("hyperliquid", HL_URL, {"type": "fundingHistory", "coin": coin, "startTime": start})
            for r in rows:
                conn.execute("INSERT OR IGNORE INTO funding_hist VALUES(?,?,?,?,?,?)",
                             (coin, int(r["time"]), float(r["fundingRate"]), float(r.get("premium") or 0),
                              "hyperliquid:fundingHistory", ts))
            c = post_json("hyperliquid", HL_URL, {"type": "candleSnapshot", "req": {
                "coin": coin, "interval": "1h", "startTime": now_ms - 26 * 3600 * 1000, "endTime": now_ms}})
            kv_set(conn, f"hl_candles_1h:{coin}", [[int(x["t"]), float(x["c"])] for x in c], "hyperliquid:candleSnapshot")
        except Exception as e:
            record_error(conn, "derivs", "hyperliquid:history", f"{coin}: {e}")
