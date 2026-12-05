"""GoPlus token security, cached 12 h (within the spec's 6-24 h). Missing evidence = UNRESOLVED, never PASS."""
import hashlib, json, logging, os, time, urllib.error, urllib.request
from common import UA, now_iso, record_error, Budget

log = logging.getLogger("security")
TTL = 12 * 3600
BUDGET = Budget(0.04, 1)         # one batch call per 25 s: GoPlus limits addresses/min, not just calls
BATCH = 10
_tok = {"v": None, "exp": 0}


class RateLimited(Exception):
    pass


def _access_token():
    if _tok["v"] and time.time() < _tok["exp"]:
        return _tok["v"]
    k, s = os.environ.get("GOPLUS_APP_KEY"), os.environ.get("GOPLUS_APP_SECRET")
    if not (k and s):
        return None
    t = int(time.time())
    body = json.dumps({"app_key": k, "time": t, "sign": hashlib.sha1((k + str(t) + s).encode()).hexdigest()}).encode()
    BUDGET.take()
    req = urllib.request.Request("https://api.gopluslabs.io/api/v1/token", data=body,
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    d = json.loads(urllib.request.urlopen(req, timeout=30).read())
    _tok["v"] = d["result"]["access_token"]
    _tok["exp"] = time.time() + int(d["result"].get("expires_in", 3600)) - 120
    return _tok["v"]


def _fetch(addrs):
    at = _access_token()
    for attempt in range(4):
        BUDGET.take()
        req = urllib.request.Request(
            "https://api.gopluslabs.io/api/v1/token_security/1?contract_addresses=" + ",".join(addrs),
            headers={"User-Agent": UA, **({"Authorization": at} if at else {})})
        try:
            d = json.loads(urllib.request.urlopen(req, timeout=40).read())
            if d.get("code") == 1:
                return {a.lower(): v for a, v in (d.get("result") or {}).items()}
            log.warning("GoPlus code %s: %s", d.get("code"), d.get("message"))
            if d.get("code") == 4029:            # rate limited: one 15 s retry, then give up for this run
                if attempt >= 1:
                    raise RateLimited("GoPlus 4029 too many requests")
                time.sleep(15)
                continue
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            log.warning("GoPlus attempt %d: %s", attempt + 1, e)
        time.sleep(2 ** attempt * 2)
    raise RuntimeError("GoPlus failed")


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def classify(r):
    """Hard failures block trust. Anything unknown stays UNRESOLVED."""
    if not r:
        return "UNRESOLVED", ["no GoPlus record"]
    fails = []
    if r.get("is_honeypot") == "1":
        fails.append("honeypot")
    if r.get("cannot_sell_all") == "1":
        fails.append("cannot_sell_all")
    if r.get("cannot_buy") == "1":
        fails.append("cannot_buy")
    bt, st = _num(r.get("buy_tax")), _num(r.get("sell_tax"))
    if st is not None and st >= 0.10:
        fails.append(f"sell_tax {st:.0%}")
    if bt is not None and bt >= 0.10:
        fails.append(f"buy_tax {bt:.0%}")
    if r.get("transfer_pausable") == "1" and r.get("owner_address") not in (None, "", "0x0000000000000000000000000000000000000000"):
        fails.append("owner can pause transfers")
    if fails:
        return "FAIL", fails
    if r.get("is_honeypot") is None or st is None:
        return "UNRESOLVED", ["honeypot / sell tax not reported"]
    return "PASS", []


def ensure(conn, tokens):
    """Refresh stale/missing cache rows for `tokens`. Returns {token: row}."""
    now = int(time.time())
    have = {r["token"]: r for r in conn.execute(
        f"SELECT * FROM security_cache WHERE token IN ({','.join('?' * len(tokens))})", tokens)} if tokens else {}
    stale = [t for t in tokens if t not in have or now - have[t]["fetched_ts"] > TTL]
    for i in range(0, len(stale), BATCH):
        chunk = stale[i:i + BATCH]
        try:
            res = _fetch(chunk)
        except RateLimited as e:
            record_error(conn, "security", "goplus", f"{e}; {len(stale) - i} tokens left UNRESOLVED until next run")
            for t in stale[i:]:
                if t not in have:
                    conn.execute("""INSERT OR REPLACE INTO security_cache(token,status,fail_reasons,fetched_ts,source,ts)
                                    VALUES(?,?,?,?,?,?)""", (t, "UNRESOLVED", "GoPlus rate-limited", 0,
                                                             "goplus:token_security/1", now_iso()))
            break
        except Exception as e:
            record_error(conn, "security", "goplus", e)
            res = None
        ts = now_iso()
        for t in chunk:
            if res is None and t in have:
                continue                       # keep the older cached record; age is visible via fetched_ts
            r = (res or {}).get(t)
            status, reasons = classify(r) if res is not None else ("UNRESOLVED", ["GoPlus unreachable"])
            holders = r.get("holders") if r else None
            top10 = sum(_num(h.get("percent")) or 0 for h in holders[:10]) if holders else None
            conn.execute("""INSERT OR REPLACE INTO security_cache VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (t, status, "; ".join(reasons), (r or {}).get("is_honeypot"), (r or {}).get("cannot_sell_all"),
                          _num((r or {}).get("buy_tax")), _num((r or {}).get("sell_tax")), (r or {}).get("is_blacklisted"),
                          (r or {}).get("is_mintable"), (r or {}).get("owner_address"), (r or {}).get("hidden_owner"),
                          (r or {}).get("transfer_pausable"), int(r["holder_count"]) if r and r.get("holder_count") else None,
                          top10, json.dumps(r)[:20000] if r else None, now, "goplus:token_security/1", ts))
    return {r["token"]: dict(r) for r in conn.execute(
        f"SELECT * FROM security_cache WHERE token IN ({','.join('?' * len(tokens))})", tokens)} if tokens else {}
