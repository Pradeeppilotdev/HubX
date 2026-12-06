"""Derivatives-layer live feed: Binance USD-M + spot 1h klines, OI / long-short metrics, funding, Deribit DVOL (BTC), into the
lane's store, and the derivatives-layer verdict per coin at the latest closed 1h bar. Public REST only, stdlib only.

Tables (same shapes the backtest uses): bn_k1h, bn_s1h, bn_h1m, bn_funding, bn_dvol, plus deriv_slopes (slope cache) and
deriv_layer (one code per coin per evaluated hour). Seeded once from the backtest download (backtest/data/bn.sqlite) so
the 30-90 day z windows are warm on day one; topped up from REST on every new hourly close; pruned to 130 days.
"""
import json, logging, os, sqlite3, time, urllib.error, urllib.parse, urllib.request

import derivs
from store import kv_get, kv_set, HOUR, DAY, MIN

log = logging.getLogger("price-lane")
FAPI, SAPI = "https://fapi.binance.com", "https://api.binance.com"
DERIBIT = "https://www.deribit.com/api/v2/public/get_volatility_index_data"
KEEP = 130 * DAY



class Rest:
    def __init__(self, spacing=0.25):
        self.spacing, self.last, self.calls = spacing, 0.0, 0

    def get(self, url, params, tries=4):
        q = url + "?" + urllib.parse.urlencode(params)
        for i in range(tries):
            wait = self.spacing - (time.time() - self.last)
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
            self.calls += 1
            try:
                with urllib.request.urlopen(urllib.request.Request(q, headers={"User-Agent": "hubx-price-lane/2"}),
                                            timeout=20) as r:
                    return json.loads(r.read())
            except urllib.error.HTTPError as e:
                if e.code == 400:
                    return None  # unknown symbol / bad range: treated as no data
                if e.code in (418, 429, 500, 502, 503, 504) and i < tries - 1:
                    time.sleep(5 * (i + 1) ** 2)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if i < tries - 1:
                    time.sleep(3 * (i + 1))
                    continue
                raise


def ensure(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS bn_k1h(coin TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, tbv REAL, qv REAL, tbq REAL,
        PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS bn_s1h(coin TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, tbv REAL, qv REAL, tbq REAL,
        PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS bn_h1m(coin TEXT, ts INTEGER, oi REAL, ls_g REAL, ls_tp REAL, PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS bn_funding(coin TEXT, ts INTEGER, rate REAL, interval_h REAL, PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS bn_dvol(coin TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS deriv_slopes(coin TEXT, ts INTEGER, js TEXT, PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS deriv_layer(coin TEXT, ts INTEGER, code TEXT, PRIMARY KEY(coin, ts)) WITHOUT ROWID;
    """)


def seed(c, coins, seed_db, now):
    """One-time copy of the last 130 days from the backtest download for coins not yet in the live store."""
    done = set(kv_get(c, "deriv_seeded", []))
    todo = [n for n in coins if n not in done]
    if not todo or not os.path.exists(seed_db):
        return
    s = sqlite3.connect(f"file:{seed_db}?mode=ro", uri=True)
    lo = now - KEEP
    for n in todo:
        for tbl, cols in (("bn_k1h", 10), ("bn_s1h", 10), ("bn_h1m", 5), ("bn_funding", 4), ("bn_dvol", 6)):
            try:
                rows = s.execute(f"SELECT * FROM {tbl} WHERE coin=? AND ts>=?", (n, lo)).fetchall()
            except sqlite3.OperationalError:
                rows = []
            c.executemany(f"INSERT OR IGNORE INTO {tbl} VALUES({','.join('?' * cols)})", rows)
        done.add(n)
    kv_set(c, "deriv_seeded", sorted(done))
    c.commit()
    log.info("derivatives layer: seeded %d coins from the backtest download", len(todo))


def symbols(rest, c, now, manifest_path, coins):
    """coin -> (perp symbol or None, spot symbol or None); exchangeInfo cached for a day."""
    ex = kv_get(c, "bn_exchange_info")
    if not ex or now - ex["ts"] > DAY:
        f = rest.get(FAPI + "/fapi/v1/exchangeInfo", {})
        sp = rest.get(SAPI + "/api/v3/exchangeInfo", {"permissions": "SPOT"})
        ex = {"ts": now,
              "perp": sorted(x["symbol"] for x in (f or {}).get("symbols", [])
                             if x.get("contractType") == "PERPETUAL" and x.get("status") == "TRADING" and x["symbol"].endswith("USDT")),
              "spot": sorted(x["symbol"] for x in (sp or {}).get("symbols", []) if x.get("status") == "TRADING" and x["symbol"].endswith("USDT"))}
        kv_set(c, "bn_exchange_info", ex)
    perp, spot = set(ex["perp"]), set(ex["spot"])
    man = {}
    if os.path.exists(manifest_path):
        m = json.load(open(manifest_path))
        man = {"perp": m.get("symbol_map", {}), "spot": m.get("spot_symbol_map", {})}

    def guess(coin):
        return ("1000" + coin[1:] if coin.startswith("k") and coin[1:].isupper() else coin) + "USDT"
    out = {}
    for coin in coins:
        p = man.get("perp", {}).get(coin) or guess(coin)
        s_ = man.get("spot", {}).get(coin) or (coin + "USDT")
        out[coin] = (p if p in perp else None, s_ if s_ in spot else None)
    return out


def _klines(rest, c, tbl, url, coin, sym, now):
    last = c.execute(f"SELECT MAX(ts) FROM {tbl} WHERE coin=?", (coin,)).fetchone()[0]
    start = (last + HOUR) if last else now - KEEP
    # holes in the last 35 days (the 30-day CVD volume window) are refetched; REST has the full history
    have = c.execute(f"SELECT COUNT(*) FROM {tbl} WHERE coin=? AND ts>=?", (coin, now - 35 * DAY)).fetchone()[0]
    if last and have < 0.98 * 35 * 24 - 2:
        start = min(start, now - now % HOUR - 35 * DAY)
    while start + HOUR <= now:
        rows = rest.get(url, {"symbol": sym, "interval": "1h", "startTime": start, "limit": 1000}) or []
        closed = [r for r in rows if int(r[0]) + HOUR <= now]
        c.executemany(f"INSERT OR REPLACE INTO {tbl} VALUES(?,?,?,?,?,?,?,?,?,?)",
                      [(coin, int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]), float(r[9]),
                        float(r[7]), float(r[10])) for r in closed])
        if len(rows) < 1000 or not closed:
            break
        start = int(closed[-1][0]) + HOUR


def _metrics(rest, c, coin, sym, now):
    """5-min OI, account L/S, top-trader position L/S -> one row per closed hour T: latest label in [T-15, T-5] min."""
    last = c.execute("SELECT MAX(ts) FROM bn_h1m WHERE coin=?", (coin,)).fetchone()[0]
    start = max((last or 0) - HOUR, now - 29 * DAY)
    by = {}
    for path, key, col in (("/futures/data/openInterestHist", "sumOpenInterest", 0),
                           ("/futures/data/globalLongShortAccountRatio", "longShortRatio", 1),
                           ("/futures/data/topLongShortPositionRatio", "longShortRatio", 2)):
        st = start
        while st < now:
            rows = rest.get(FAPI + path, {"symbol": sym, "period": "5m", "startTime": st, "limit": 500}) or []
            for r in rows:
                by.setdefault(int(r["timestamp"]), [None, None, None])[col] = float(r[key])
            if len(rows) < 500:
                break
            st = int(rows[-1]["timestamp"]) + 1
    hours = {}
    for ts in sorted(by):
        hT = -(-(ts + 5 * MIN) // HOUR) * HOUR
        if ts >= hT - 15 * MIN and hT <= now:
            hours[hT] = by[ts]
    c.executemany("INSERT OR REPLACE INTO bn_h1m VALUES(?,?,?,?,?)", [(coin, h, *v) for h, v in hours.items()])


def _funding(rest, c, coin, sym, now):
    last = c.execute("SELECT MAX(ts) FROM bn_funding WHERE coin=?", (coin,)).fetchone()[0]
    rows = rest.get(FAPI + "/fapi/v1/fundingRate", {"symbol": sym, "startTime": (last + 1) if last else now - KEEP,
                                                     "limit": 1000}) or []
    c.executemany("INSERT OR REPLACE INTO bn_funding VALUES(?,?,?,?)",
                  [(coin, int(r["fundingTime"]), float(r["fundingRate"]), None) for r in rows])


def _dvol(rest, c, coin, now):
    last = c.execute("SELECT MAX(ts) FROM bn_dvol WHERE coin=?", (coin,)).fetchone()[0]
    st = (last + HOUR) if last else now - KEEP
    while st + HOUR <= now:
        r = rest.get(DERIBIT, {"currency": coin, "resolution": 3600, "start_timestamp": st, "end_timestamp": now})
        data = ((r or {}).get("result") or {}).get("data") or []
        closed = [x for x in data if int(x[0]) + HOUR <= now]
        c.executemany("INSERT OR REPLACE INTO bn_dvol VALUES(?,?,?,?,?,?)",
                      [(coin, int(x[0]), float(x[1]), float(x[2]), float(x[3]), float(x[4])) for x in closed])
        if len(data) < 1000 or not closed:
            break
        st = int(closed[-1][0]) + HOUR


def layer(c, coins, now, T, seed_db, manifest_path):
    """{coin: decoded layer verdict at the latest closed 1h bar} (None = inert). Fetch + compute once per new hour;
    the other 15-min refreshes reuse the stored result (the layer evaluates on the 1h close)."""
    ensure(c)
    Hc = now - now % HOUR
    new_hour = kv_get(c, "deriv_hour") != Hc
    # coins that joined the universe after this hour was evaluated (daily universe roll) are evaluated now, not an hour later
    done = {r[0] for r in c.execute("SELECT coin FROM deriv_layer WHERE ts=?", (Hc,))}
    todo = list(coins) if new_hour else [n for n in coins if n not in done]
    if todo:
        t_start = time.time()
        rest = Rest()
        seed(c, todo, seed_db, now)
        try:
            syms = symbols(rest, c, now, manifest_path, todo)
        except Exception as e:
            log.warning("derivatives layer: exchangeInfo failed (%s); layer inert this hour", e)
            syms = {}
        for n in todo:
            perp, spot = syms.get(n, (None, None))
            try:
                if perp:
                    _klines(rest, c, "bn_k1h", FAPI + "/fapi/v1/klines", n, perp, now)
                    _metrics(rest, c, n, perp, now)
                    _funding(rest, c, n, perp, now)
                if spot:
                    _klines(rest, c, "bn_s1h", SAPI + "/api/v3/klines", n, spot, now)
                if n == "BTC":
                    _dvol(rest, c, n, now)
                c.commit()
            except Exception as e:
                log.warning("derivatives layer: Binance top-up failed for %s: %s", n, e)
            try:
                grid_h = T["deriv_window_h"] + T["deriv_cvd_vol_window_h"] + 24  # z window + CVD volume window + slack
                cache = {ts: json.loads(js) for ts, js in
                         c.execute("SELECT ts, js FROM deriv_slopes WHERE coin=? AND ts>=?", (n, Hc - grid_h * HOUR))}
                before = set(cache)
                H = derivs.Hourly(c, n, Hc - grid_h * HOUR, Hc, T)
                res = derivs.run(H, T, {Hc}, cache).get(Hc) if H.has_perp else None
                c.executemany("INSERT OR REPLACE INTO deriv_slopes VALUES(?,?,?)",
                              [(n, ts, json.dumps(v)) for ts, v in cache.items() if ts not in before and ts <= Hc - 2 * HOUR])
                c.execute("INSERT OR REPLACE INTO deriv_layer VALUES(?,?,?)", (n, Hc, derivs.encode(res) if res else None))
                c.commit()
            except Exception as e:
                log.warning("derivatives layer: layer failed for %s: %s", n, e)
        for tbl in ("bn_k1h", "bn_s1h", "bn_h1m", "bn_funding", "bn_dvol", "deriv_slopes", "deriv_layer"):
            c.execute(f"DELETE FROM {tbl} WHERE ts<?", (now - KEEP,))
        kv_set(c, "deriv_hour", Hc)
        c.commit()
        log.info("derivatives layer: hour %s evaluated for %d coins%s in %.0fs (%d Binance/Deribit calls)",
                 time.strftime("%H:%M", time.gmtime(Hc / 1000)), len(todo), "" if new_hour else " (joined mid-hour)",
                 time.time() - t_start, rest.calls)
    out = {}
    for n, code in c.execute("SELECT coin, code FROM deriv_layer WHERE ts=?", (Hc,)):
        out[n] = derivs.decode(code)
    return out, Hc
