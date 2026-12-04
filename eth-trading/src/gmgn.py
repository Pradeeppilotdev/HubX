"""GMGN discovery: 12 orthogonal first-page rankings (4 windows x 3 metrics) on chain=eth, paced ~1.2 s,
union by lowercase address, every provenance kept in gmgn_obs. GMGN nominates tokens only; it never picks pools."""
import json, logging, os, time, urllib.error, urllib.parse, urllib.request, uuid
from common import UA, now_iso, record_error

log = logging.getLogger("gmgn")
HOST = "https://openapi.gmgn.ai"
WINDOWS = ["5m", "1h", "6h", "24h"]
LIMIT = 100
# The API only sorts by change1m/change5m/change1h. For 6h/24h the closest supported price-change order is change1h;
# provenance records the exact order_by used (spec flags this naming as UNSURE).
METRICS = {"volume": lambda w: "volume", "swaps": lambda w: "swaps",
           "price_change": lambda w: "change5m" if w == "5m" else "change1h"}
# Explicit filter: only exclude known honeypots. GMGN's ETH default (not_honeypot verified renounced) would silently
# drop unverified / owner-held tokens; security is judged by GoPlus instead.
FILTERS = ["not_honeypot"]
PACE = 1.2
_last = [0.0]


def _get(params):
    key = os.environ.get("GMGN_API_KEY")
    if not key:
        raise RuntimeError("GMGN_API_KEY missing")
    for attempt in range(5):
        wait = _last[0] + PACE - time.time()
        if wait > 0:
            time.sleep(wait)
        q = dict(params, timestamp=int(time.time()), client_id=str(uuid.uuid4()))
        url = HOST + "/v1/market/rank?" + urllib.parse.urlencode(q, doseq=True)
        req = urllib.request.Request(url, headers={"X-APIKEY": key, "User-Agent": UA})
        _last[0] = time.time()
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.loads(r.read())
            inner = d.get("data") or {}
            if d.get("code") != 0 or inner.get("code", 0) != 0:
                raise RuntimeError(f"GMGN code {d.get('code')}/{inner.get('code')}: {str(d)[:200]}")
            return inner["data"]["rank"]
        except urllib.error.HTTPError as e:
            body = e.read()[:300]
            if e.code == 429:
                reset = e.headers.get("X-RateLimit-Reset")
                try:
                    reset_at = json.loads(body).get("reset_at") or (int(reset) if reset else None)
                except Exception:
                    reset_at = int(reset) if reset and reset.isdigit() else None
                delay = max(2, (reset_at - time.time()) if reset_at else 2 ** attempt * 2)
                log.warning("GMGN 429, waiting %.0fs", min(delay, 330))
                time.sleep(min(delay, 330))
                continue
            if e.code in (401, 403):
                raise RuntimeError(f"GMGN HTTP {e.code}: {body!r}")
            time.sleep(2 ** attempt)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            log.warning("GMGN attempt %d: %s", attempt + 1, e)
            time.sleep(2 ** attempt)
    raise RuntimeError("GMGN rank failed after retries")


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def run(conn):
    ts = now_iso()
    run_id = conn.execute("INSERT INTO gmgn_runs(ts,filters,status,source) VALUES(?,?,?,?)",
                          (ts, ",".join(FILTERS), "running", "gmgn:/v1/market/rank")).lastrowid
    ok = bad = 0
    for w in WINDOWS:
        for metric, ob in METRICS.items():
            order_by = ob(w)
            try:
                rows = _get({"chain": "eth", "interval": w, "order_by": order_by, "direction": "desc",
                             "limit": LIMIT, "filters": FILTERS})
                ok += 1
            except Exception as e:
                bad += 1
                record_error(conn, "gmgn", f"gmgn:{w}:{metric}", e)
                continue
            obs = int(time.time())
            conn.execute("BEGIN")
            for i, r in enumerate(rows, 1):
                a = (r.get("address") or "").lower()
                if not a.startswith("0x") or len(a) != 42:
                    continue
                conn.execute("""INSERT OR REPLACE INTO gmgn_obs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                             (run_id, w, metric, order_by, int(r.get("rank") or i), a, r.get("symbol"), _f(r.get("price")),
                              _f(r.get("volume")), r.get("swaps"), r.get("buys"), r.get("sells"), _f(r.get("liquidity")),
                              _f(r.get("market_cap")), r.get("holder_count"), _f(r.get("top_10_holder_rate")),
                              _f(r.get("price_change_percent")), r.get("is_honeypot"), _f(r.get("buy_tax")),
                              _f(r.get("sell_tax")), r.get("creation_timestamp") or r.get("open_timestamp"),
                              r.get("launchpad_platform"), obs, "gmgn:/v1/market/rank", ts))
            conn.execute("COMMIT")
    n = conn.execute("SELECT count(DISTINCT token) FROM gmgn_obs WHERE run_id=?", (run_id,)).fetchone()[0]
    conn.execute("UPDATE gmgn_runs SET calls_ok=?, calls_failed=?, tokens=?, status=? WHERE id=?",
                 (ok, bad, n, "ok" if ok else "failed", run_id))
    log.info("GMGN run %d: %d/%d calls ok, %d unique tokens", run_id, ok, ok + bad, n)
    return run_id if ok else None
