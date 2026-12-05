"""UNISWAP TRADING API quotes (read-only: HubX never signs or sends a transaction).

POST https://trade-api.gateway.uniswap.org/v1/quote with x-api-key (UNISWAP_API_KEY from ~/hubx/.env).
Input is native ETH (or USDC when the token's main pool is quoted in a stablecoin); output is the token; chain 1;
protocols V2/V3/V4 (CLASSIC routing). The swapper is a fixed placeholder address: the quote needs one, and nothing is
ever signed. The API chooses its own route; we record it and compare it with our main pool.

Price impact for sizing: impact(x) = [1 - out(x) * mid / x] - route fee, where mid is our main pool's on-chain price
(2-minute observation), route fee is the pool fee tiers on the API's route, and the token's buy tax (GoPlus) is a fee
too, not impact. A cost that is the same at $5 as at $100 on the same pools (fixed offset: an undisclosed tax, or our
mid lagging the route's pool) is reported separately and not counted as impact. Not used: the API's own `priceImpact`
(not monotonic in size; it seems to be measured per chosen pool and to include its fee tier) and a small reference quote
(the router picks different, gas-aware routes for tiny sizes, some through off-market dust pools). See FEEDBACK.md.
Max buy under 2% = bracket from the $100/$1000 quotes (probe $5k/$20k above), then 3 geometric bisection steps."""
import json, logging, math, os, time, urllib.error, urllib.request
from common import Budget, BUDGETS, STABLES, WETH, kv_get, kv_set
from chain import quote_usd_now

log = logging.getLogger("uniswap_api")
BASE = "https://trade-api.gateway.uniswap.org/v1"
NATIVE = "0x0000000000000000000000000000000000000000"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
PERMIT2 = "0x000000000022d473030f116ddee9f6b43ac78ba3"
SWAPPER = "0x1111111111111111111111111111111111111111"   # placeholder swapper for read-only quotes; not a wallet
# Schedule (spec 2026-12-05: under 15k calls/day): HOT/HOT_STRETCHED/COOLING every cycle, WAIT every 30 min, any
# token at once when its label differs from the label it was last quoted under. A refresh is 2 calls ($100, $1000);
# the 2%-size search (+$5 offset check, bisection) reruns only when stale or when the fresh quotes cross its bracket.
HOT_LABELS = ("HOT", "HOT_STRETCHED", "COOLING")
TRADEABLE = HOT_LABELS + ("WAIT",)
HOT_TTL = 60                 # "every cycle" (cycles are ~120 s apart)
WAIT_TTL = 1800
SIZE_TTL = {"hot": 3600, "wait": 8 * 3600}
DAILY_CAP = 14500            # hard stop per UTC day (target < 15k), counted from kv budget_day:<date>
CALLS_PER_CYCLE = 150        # hard cap per 2-minute cycle
Q_TINY, Q_SMALL, Q_LARGE = 5, 100, 1000
PROBE_UP = [5000, 20000]     # if $1000 is still under 2%: probe up to $20k (then "at least $20k")
BISECT_STEPS = 3
MAX_IMPACT = 0.02
MID_DISAGREE = 0.05        # API price vs our main-pool mid differ by more than this -> max size UNRESOLVED
COOL_429 = 60                # after repeated 429s, stop calling for this long
BUDGETS.setdefault("uniswap", Budget(4.0, 4))    # observed X-Ratelimit-Limit 6 (per second, it appears); pace at 4/s


class QuoteError(Exception):
    pass


class _State:
    calls = 0
    day_used = 0
    cool_until = 0.0
    reasons = {}


def key():
    k = os.environ.get("UNISWAP_API_KEY")
    if not k:
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env")
        if os.path.exists(p):                         # ~/hubx/.env (shared HubX key file)
            for line in open(p):
                if line.startswith("UNISWAP_API_KEY="):
                    k = line.split("=", 1)[1].strip().strip('"')
                    os.environ["UNISWAP_API_KEY"] = k
    return k


def new_cycle(conn=None):
    _State.calls, _State.reasons = 0, {}
    if conn is not None:
        day = kv_get(conn, "budget_day:" + time.strftime("%Y-%m-%d", time.gmtime()), {}) or {}
        _State.day_used = day.get("uniswap", 0)


def cycle_summary():
    return ", ".join(f"{k} {n}" for k, n in sorted(_State.reasons.items())) or "nothing due"


def _due(c, label, now):
    if not c:
        return "new"
    if c.get("label_at_quote") not in (None, label):
        return "label_changed"
    age = now - c.get("ts", 0)
    if label in HOT_LABELS:
        return "every_cycle" if age >= HOT_TTL else None
    return "wait_30m" if age >= WAIT_TTL else None


def priority(conn, token, label, now):
    """Sort key for the cycle: label changes first, then HOT/HOT_STRETCHED/COOLING, then WAIT; oldest quote first."""
    if label not in TRADEABLE:
        return (9, 0)
    c = kv_get(conn, f"uq:{token}")
    rank = {"label_changed": 0, "new": 1, "every_cycle": 2, "wait_30m": 3, None: 5}[_due(c, label, now)]
    return (rank, (c or {}).get("ts", 0))


def _post(path, body):
    if time.time() < _State.cool_until:
        raise QuoteError("rate-limited: API paused after repeated 429s")
    if _State.calls >= CALLS_PER_CYCLE:
        raise QuoteError("cycle call budget used")
    if _State.day_used + _State.calls >= DAILY_CAP:
        raise QuoteError("daily call budget reached")
    h = {"Content-Type": "application/json", "x-api-key": key(), "User-Agent": "hubx-eth-trading/1 (read-only quotes)"}
    for attempt in range(3):
        BUDGETS["uniswap"].take()
        _State.calls += 1
        try:
            with urllib.request.urlopen(urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers=h),
                                        timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raw = e.read()[:400].decode("utf-8", "replace")
            if e.code == 429:
                ra = e.headers.get("Retry-After") if e.headers else None
                d = float(ra) if ra and ra.replace(".", "").isdigit() else 2 ** attempt * 2
                log.warning("429 from Trading API; sleeping %.1fs", d)
                time.sleep(d)
                continue
            try:
                j = json.loads(raw)
                msg = f"HTTP {e.code} {j.get('errorCode')}: {j.get('detail')}"
            except Exception:
                msg = f"HTTP {e.code}: {raw[:160]}"
            raise QuoteError(msg)
        except Exception as e:
            if attempt == 2:
                raise QuoteError(f"{type(e).__name__}: {e}")
            time.sleep(1 + attempt)
    _State.cool_until = time.time() + COOL_429
    raise QuoteError("HTTP 429 after 3 attempts")


def _route(q):
    paths = []
    for path in q.get("route") or []:
        hops = [{"type": h.get("type"), "address": (h.get("address") or "").lower(), "fee": h.get("fee"),
                 "hooks": h.get("hooks"), "in": (h.get("tokenIn") or {}).get("symbol"),
                 "out": (h.get("tokenOut") or {}).get("symbol")} for h in path]
        amt_in = int(path[0].get("amountIn") or 0) if path else 0
        paths.append({"hops": hops, "amount_in": amt_in})
    tot = sum(p["amount_in"] for p in paths) or 1
    for p in paths:
        p["share"] = round(p["amount_in"] / tot, 4)
    return paths


def _one(token, dec, tin, amount_raw):
    j = _post("/quote", {"type": "EXACT_INPUT", "amount": str(int(amount_raw)), "tokenInChainId": 1, "tokenOutChainId": 1,
                         "tokenIn": tin, "tokenOut": token, "swapper": SWAPPER, "protocols": ["V2", "V3", "V4"],
                         "routingPreference": "BEST_PRICE"})
    q = j.get("quote") or {}
    out = int((q.get("output") or {}).get("amount") or 0)
    if j.get("routing") != "CLASSIC" or not out:
        raise QuoteError(f"unexpected response: routing={j.get('routing')} output={out}")
    return {"out_raw": out, "tokens_out": out / 10 ** dec, "gas_usd": float(q["gasFeeUSD"]) if q.get("gasFeeUSD") else None,
            "api_price_impact_pct": q.get("priceImpact"), "api_slippage_pct": q.get("slippage"),
            "route": _route(q), "router": ((j.get("swapTransaction") or {}).get("to") or "").lower() or None,
            "approval_needed": j.get("isTokenApprovalApplicable"), "request_id": j.get("requestId")}


def route_fee(paths):
    """Input-share-weighted pool fee of the route (fee is in hundredths of a bip: 3000 = 0.30%). v2 hops are 0.30%.
    A v4 dynamic-fee flag (>= 0x800000) or a missing fee counts as 0 (unknown; then impact includes that fee)."""
    tot = 0.0
    for p in paths:
        keep = 1.0
        for h in p["hops"]:
            f = h.get("fee")
            f = 3000 if h.get("type") == "v2-pool" and f is None else int(f) if f not in (None, "") else 0
            keep *= 1 - (f / 1e6 if f < 0x800000 else 0)
        tot += p["share"] * (1 - keep)
    return tot


def _round2(x):
    if x <= 0:
        return x
    p = 10 ** (math.floor(math.log10(x)) - 1)
    return math.floor(x / p) * p


def quote_token(conn, ep, label, main_price_usd, now, buy_tax=0.0):
    """Quote bundle for one tradeable token, on the schedule above (kv uq:<token>). Returns (bundle, from_cache).
    When nothing is due, or the budget is used, the cached bundle is returned (its quoted_at shows its age)."""
    token, dec = ep["token"], ep["token_decimals"]
    c = kv_get(conn, f"uq:{token}")
    why = _due(c, label, now)
    if why is None:
        if c.get("status") == "ERROR":
            raise QuoteError(c["why"] + " (cached)")
        return c, True
    group = "hot" if label in HOT_LABELS else "wait"
    full = (not c or c.get("status") != "OK" or now - c.get("sized_ts", 0) > SIZE_TTL[group])
    try:
        b = _measure(conn, ep, main_price_usd, now, buy_tax, None if full else c)
    except QuoteError as e:
        budget = any(w in str(e) for w in ("budget", "rate-limited", "429"))
        if c and c.get("status") == "OK" and now - c.get("ts", 0) < WAIT_TTL:
            return c, True                  # budget used / API failed: keep the recent quote, it shows quoted_at
        if not budget:                      # e.g. no route: remember it so it follows the same schedule, not every cycle
            _State.reasons[why] = _State.reasons.get(why, 0) + 1
            kv_set(conn, f"uq:{token}", {"status": "ERROR", "why": str(e)[:200], "ts": now, "label_at_quote": label,
                                         "refresh": why}, "uniswap_api")
        raise
    b["label_at_quote"], b["refresh"] = label, why
    _State.reasons[why] = _State.reasons.get(why, 0) + 1
    kv_set(conn, f"uq:{token}", b, "uniswap_api")
    return b, False


def _measure(conn, ep, main_price_usd, now, buy_tax, prev, q0=None):
    """prev=None: full sizing. prev=cached bundle: refresh $100/$1000 only, keep prev's 2% size unless the new quotes
    cross its bracket (then fall back to a full search)."""
    token, dec = ep["token"], ep["token_decimals"]
    stable_in = ep["quote_token"] in STABLES
    tin = USDC if stable_in else NATIVE
    in_usd = 1.0 if stable_in else quote_usd_now(conn, WETH)
    if not in_usd or dec is None:
        raise QuoteError("no ETH/USD price or token decimals")
    in_dec = 6 if stable_in else 18
    raw = lambda usd: usd / in_usd * 10 ** in_dec
    if not main_price_usd:
        raise QuoteError("no main-pool mid price to measure impact against")
    q = dict(q0 or {})      # quotes already fetched this cycle (bracket change -> full search reuses them)

    def get(usd):
        if usd not in q:
            q[usd] = _one(token, dec, tin, raw(usd))
        return q[usd]

    def cost(usd):          # execution cost vs our main pool's on-chain mid price (fees + impact)
        return 1 - get(usd)["tokens_out"] * main_price_usd / usd

    def raw_imp(usd):       # minus the fee tiers on the API's route (input-share weighted) and the token's buy tax
        return cost(usd) - route_fee(get(usd)["route"]) - buy_tax

    offset = 0.0

    def imp(usd):           # minus a fixed offset seen at every size (undisclosed tax / price offset), see below
        return raw_imp(usd) - offset

    calls0 = _State.calls
    c100 = cost(Q_SMALL)
    if abs(c100) > MID_DISAGREE:
        b = {"status": "UNRESOLVED", "why": f"API $100 price and main-pool mid disagree by {c100 * 100:+.1f}%",
             "quote_100usd": {"usd_in": Q_SMALL, **{k: get(Q_SMALL)[k] for k in ("tokens_out", "gas_usd", "api_price_impact_pct", "route")}},
             "input": "USDC" if stable_in else "ETH", "ts": now, "calls": _State.calls - calls0}
        return b
    # Fixed offset: a $5 quote through the SAME pools as the $100 quote shows the cost that does not grow with size
    # (an undisclosed transfer tax, or our mid lagging the route's pool). Only a positive offset on an identical route
    # is removed; tiny trades on a different (gas-cheaper) route say nothing about this route.
    pools = lambda usd: {h["address"] for p in get(usd)["route"] for h in p["hops"]}
    if prev is not None:
        offset = (prev.get("fixed_offset_pct") or 0) / 100
    elif pools(Q_TINY) <= pools(Q_SMALL) and raw_imp(Q_TINY) > 0:
        offset = raw_imp(Q_TINY)
    i100, i1000 = imp(Q_SMALL), imp(Q_LARGE)
    if prev is not None:
        pm = prev.get("max_buy_usd_2pct") or 0
        bracket = 0 if pm < Q_SMALL else 1 if pm < Q_LARGE else 2      # where the 2% size sat last time
        now_b = 0 if i100 >= MAX_IMPACT else 1 if i1000 >= MAX_IMPACT else 2
        if bracket == now_b:                                           # same bracket: keep the size, refresh quotes
            mx, note, sized_ts = prev.get("max_buy_usd_2pct"), prev.get("max_buy_note"), prev.get("sized_ts", prev.get("ts"))
            return _pack_bundle(get, imp, cost, q, stable_in, tin, mx, note, main_price_usd, buy_tax, offset, now, sized_ts, prev)
        return _measure(conn, ep, main_price_usd, now, buy_tax, None, q)  # moved bracket: full search
    lo, hi, note = None, None, None
    if i100 >= MAX_IMPACT:
        lo, hi = None, Q_SMALL
    elif i1000 >= MAX_IMPACT:
        lo, hi = Q_SMALL, Q_LARGE
    else:
        lo = Q_LARGE
        for u in PROBE_UP:
            if imp(u) >= MAX_IMPACT:
                hi = u
                break
            lo = u
    if hi is None:
        mx, note = lo, f"at least ${lo:,} (largest size probed)"
    else:
        if lo is None:          # even $100 moves the price >= 2%: bisect down from $100 (floor $5)
            lo = Q_TINY
            if imp(lo) >= MAX_IMPACT:
                hi, note = lo, "under $5"
        if note is None:
            for _ in range(BISECT_STEPS):
                mid = math.sqrt(lo * hi)
                if imp(mid) >= MAX_IMPACT:
                    hi = mid
                else:
                    lo = mid
            mx = lo
        else:
            mx = 0.0

    return _pack_bundle(get, imp, cost, q, stable_in, tin, mx, note, main_price_usd, buy_tax, offset, now, now, None)


def _pack_bundle(get, imp, cost, q, stable_in, tin, mx, note, mid, buy_tax, offset, now, sized_ts, prev):
    def pack(usd):
        x = get(usd)
        return {"usd_in": usd, "tokens_out": x["tokens_out"], "price_impact_pct": round(imp(usd) * 100, 3),
                "cost_vs_mid_pct": round(cost(usd) * 100, 3), "route_fee_pct": round(route_fee(x["route"]) * 100, 3),
                "api_price_impact_pct": x["api_price_impact_pct"], "gas_usd": x["gas_usd"], "route": x["route"]}
    ladder = sorted([[round(u, 2), round(imp(u) * 100, 3)] for u in q]) if prev is None else prev.get("ladder")
    return {"status": "OK", "input": "USDC" if stable_in else "ETH", "token_in": tin,
            "quote_100usd": pack(Q_SMALL), "quote_1000usd": pack(Q_LARGE),
            "max_buy_usd_2pct": _round2(mx) if mx is not None else None, "max_buy_note": note,
            "ladder": ladder, "sized_ts": sized_ts,
            "suggested_slippage_pct": q[Q_LARGE]["api_slippage_pct"],
            "router": q[Q_LARGE]["router"], "approval_needed": q[Q_LARGE]["approval_needed"],
            "mid_price_usd": mid, "buy_tax_pct": round(buy_tax * 100, 3), "fixed_offset_pct": round(offset * 100, 3),
            "calls": len(q),
            "basis": "Uniswap Trading API /v1/quote (CLASSIC, V2/V3/V4); impact = cost vs our main pool's on-chain mid "
                     "price minus the route's pool fee tiers, the token's buy tax (GoPlus) and any fixed offset seen at $5 "
                     "on the same route",
            "ts": now}
