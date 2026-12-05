"""Hyperliquid API access (paced, backoff) + the one SQLite store. stdlib only."""
import json, logging, os, sqlite3, time, urllib.error, urllib.request

API = "https://api.hyperliquid.xyz/info"
MIN, HOUR, DAY = 60_000, 3_600_000, 86_400_000
IV_MS = {"1d": DAY, "4h": 4 * HOUR, "1h": HOUR}
log = logging.getLogger("price-lane")


class Api:
    def __init__(self, spacing_s):
        self.spacing, self.last, self.calls = spacing_s, 0.0, 0

    def post(self, body, tries=5):
        for i in range(tries):
            wait = self.spacing - (time.time() - self.last)
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
            self.calls += 1
            req = urllib.request.Request(API, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "User-Agent": "hubx-price-lane/2"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.loads(r.read())
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and i < tries - 1:
                    log.warning("HTTP %s on %s, backing off", e.code, body.get("type"))
                    time.sleep(5 * (i + 1) ** 2)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if i < tries - 1:
                    log.warning("net error %s on %s, retrying", e, body.get("type"))
                    time.sleep(5 * (i + 1))
                    continue
                raise


def open_db(path):
    c = sqlite3.connect(path, timeout=30)
    c.execute("PRAGMA journal_mode=WAL")  # the liquidation process writes to the same store
    c.executescript("""
    DROP TABLE IF EXISTS candles;  -- part-1 table, replaced by bars
    CREATE TABLE IF NOT EXISTS bars(coin TEXT, iv TEXT, t INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL,
                                    PRIMARY KEY(coin, iv, t));
    CREATE TABLE IF NOT EXISTS funding(coin TEXT, t INTEGER, rate REAL, PRIMARY KEY(coin, t));
    CREATE TABLE IF NOT EXISTS oi_snapshots(ts INTEGER, coin TEXT, oi REAL, mark REAL, PRIMARY KEY(ts, coin));
    CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
    CREATE TABLE IF NOT EXISTS coin_state(coin TEXT PRIMARY KEY, v TEXT);
    """)
    cols = [r[1] for r in c.execute("PRAGMA table_info(oi_snapshots)")]
    if "premium" not in cols:
        c.execute("ALTER TABLE oi_snapshots ADD COLUMN premium REAL")
    c.commit()
    return c


def kv_get(c, k, default=None):
    r = c.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return json.loads(r[0]) if r else default


def kv_set(c, k, v):
    c.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (k, json.dumps(v)))


def state_get(c, coin):
    r = c.execute("SELECT v FROM coin_state WHERE coin=?", (coin,)).fetchone()
    return json.loads(r[0]) if r else {}


def state_set(c, coin, st):
    c.execute("INSERT OR REPLACE INTO coin_state VALUES(?,?)", (coin, json.dumps(st)))


# ------------------------------------------------------------------ candles
def topup_bars(api, c, coin, iv, now, backfill_start):
    """Backfill once from backfill_start, then only re-fetch from the last stored bar (forming bar changes)."""
    last = c.execute("SELECT MAX(t) FROM bars WHERE coin=? AND iv=?", (coin, iv)).fetchone()[0]
    start = (last - IV_MS[iv]) if last else backfill_start
    rows = api.post({"type": "candleSnapshot", "req": {"coin": coin, "interval": iv, "startTime": start, "endTime": now}})
    c.executemany("INSERT OR REPLACE INTO bars VALUES(?,?,?,?,?,?,?,?)",
                  [(coin, iv, r["t"], float(r["o"]), float(r["h"]), float(r["l"]), float(r["c"]), float(r["v"])) for r in rows])
    return len(rows)


def closed_bars(c, coin, iv, now, limit=None):
    """CLOSED bars only (t + interval <= now), oldest -> newest."""
    q = "SELECT t,o,h,l,c,v FROM bars WHERE coin=? AND iv=? AND t+?<=? ORDER BY t DESC"
    args = [coin, iv, IV_MS[iv], now]
    if limit:
        q += " LIMIT ?"
        args.append(limit)
    rows = c.execute(q, args).fetchall()[::-1]
    return [dict(t=r[0], o=r[1], h=r[2], l=r[3], c=r[4], v=r[5]) for r in rows]


def prune_bars(c, now, keep):
    for iv, n in keep.items():
        c.execute("DELETE FROM bars WHERE iv=? AND t<?", (iv, now - n * IV_MS[iv]))


# ------------------------------------------------------------------ funding
def topup_funding(api, c, coin, now, lookback_days):
    last = c.execute("SELECT MAX(t) FROM funding WHERE coin=?", (coin,)).fetchone()[0]
    start = (last + 1) if last else now - lookback_days * DAY
    n = 0
    for _ in range(5):  # <= 500 rows per page
        rows = api.post({"type": "fundingHistory", "coin": coin, "startTime": start, "endTime": now})
        if not rows:
            break
        c.executemany("INSERT OR REPLACE INTO funding VALUES(?,?,?)", [(coin, r["time"], float(r["fundingRate"])) for r in rows])
        n += len(rows)
        if len(rows) < 500:
            break
        start = rows[-1]["time"] + 1
    c.execute("DELETE FROM funding WHERE coin=? AND t<?", (coin, now - (lookback_days + 1) * DAY))
    return n


def funding_last(c, coin):
    return c.execute("SELECT MAX(t) FROM funding WHERE coin=?", (coin,)).fetchone()[0]
