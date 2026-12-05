#!/usr/bin/env python3
"""
Action layer for the Hedera meme lane (read-only).

Adds an `action` object to each verdict in out/verdicts.json WITHOUT touching
any verdict, gate, or trust rule. The poller calls build_action() from
write_verdicts(); it can also run standalone to verify on the live DB:

    .venv/bin/python meme_actions.py --check     # print actions, no file writes
    .venv/bin/python meme_actions.py --write     # enrich out/verdicts.json in place

METHOD (documented, per user spec 2026-12-05 + 2026-12-05 refinements):
  - HBAR/WHBAR (0.0.1456986) is the lane's BASE asset, not a tradeable meme.
    Its action is "base asset: no swap needed" with no quote / max_buy /
    slippage fields.
  - For every other token we quote a $100 buy on EVERY pool it trades in (the
    deepest one first, then any other SaucerSwap V1/V2 pool) and pick the route
    with the better out_USD, stating which pool won and why.
  - Price impact + max-size come from constant product on the pool price, using
    the data already held by the poller (SaucerSwap REST reserves in
    POOL_CACHE / a fresh /pools + /v2/pools fetch for the extra pools). NO
    JSON-RPC quoter (429s) and NO mirror /contracts/call slot0 read (flaky).
  - V2 pool price: the SaucerSwap REST amountA/B reserves are NOT reliable for
    concentrated-liquidity pools (verified: the SAUCE/WHBAR V2 pool's REST
    reserves imply 0.00108 SAUCE/HBAR while its live sqrtRatioX96 implies
    ~0.157). So for V2 we derive the pool price from sqrtRatioX96 (the pool's
    live tick) and treat it as the constant-product single-tick book. V1 pools
    use the REST reserves directly. This slightly under/over-states true V2
    impact but is a safe, no-extra-I/O estimate (single-tick approximation).
  - V1 fee: 0.30% (V1 pools carry no per-pool fee field).
  - V2 fee: pool.fee / 1e6 (on-chain value is hundredths of a bip: 10000=1.00%).
  - A failed/empty quote keeps the rest of the action and sets
    quote_100usd=null + quote_error.
Read-only: no wallets, keys, transactions, or chain writes.
"""
import json
import os
import sqlite3
import time

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "meme_hedera.db")
OUT_DIR = os.path.join(BASE, "out")

# ---- constants (verified against routes lane + SaucerSwap) ----
WHBAR = "0.0.1456986"            # WHBAR token -- the lane's BASE asset (not a meme)
WHBAR_CONTRACT = "0.0.1456985"   # WHBAR wrapper contract (native HBAR <-> WHBAR, 1:1)
V1_ROUTER = "0.0.3045981"        # SaucerSwap V1 Router
V2_ROUTER = "0.0.3949434"        # SaucerSwap V2 SwapRouter
SSWAP = "https://api.saucerswap.finance"
FEE_DEFAULT = 0.003              # 0.30% (V1 / unknown fee)
THIN_POOL_USD = 500.0            # warn (never block) below this max 2%-impact buy
IMPACT_TARGET = 0.02             # 2% price impact
SLIP_FLOOR = 0.5                 # suggested slippage floor, percent
SLIP_CAP = 5.0
S96 = 2 ** 96
_POOL_TTL = 60.0                 # short TTL for the extra-pool REST cache


def _fee_pct(pool):
    f = _num((pool or {}).get("fee")) or 0
    p = f / 1_000_000.0
    return p if p > 0 else FEE_DEFAULT


def _dec(tinfo):
    return (tinfo or {}).get("decimals") or 0


def _num(x):
    """Coerce a possibly-string numeric (REST reserves/fees) to float, or None."""
    if x is None:
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _res_units(pool, toks, snap, ta_id, tb_id):
    """Return (reserve_a, reserve_b, source, note) in HUMAN token units.
    Prefer live REST reserves; fall back to snapshot USD / price."""
    if pool:
        ra, rb = _num(pool.get("res_a")), _num(pool.get("res_b"))
        if ra and rb and ra > 0 and rb > 0:
            return (ra / (10 ** _dec(pool.get("ta"))), rb / (10 ** _dec(pool.get("tb"))),
                    "SaucerSwap REST reserves (live)", None)
    pa = (toks.get(ta_id) or {}).get("priceUsd") or 0
    pb = (toks.get(tb_id) or {}).get("priceUsd") or 0
    if snap and snap[2] and snap[3] and pa and pb:
        return (snap[2] / pa, snap[3] / pb, "snapshot USD reserves / price (approx)", None)
    return None, None, "no reserves available", None


def _v2_price_a_per_b(pool):
    """tokenA-per-tokenB (human) price from a V2 pool's sqrtRatioX96 (live tick).
    sqrtRatioX96 encodes sqrt(token1/token0) in RAW units, token0 = lower entity
    number. Returns None if the field is missing or tokens are unknown."""
    s = pool.get("sqrtRatioX96") or pool.get("sqrtRatio") or pool.get("sqrtPriceX96")
    ta, tb = pool.get("token_a"), pool.get("token_b")
    if not s or not ta or not tb:
        return None
    try:
        idA, idB = int(str(ta).split(".")[2]), int(str(tb).split(".")[2])
        decA, decB = _dec(pool.get("ta")), _dec(pool.get("tb"))
        raw = (int(s) / S96) ** 2            # token1_raw per token0_raw
        if idA < idB:                         # A=token0, B=token1; raw = B_raw/A_raw
            b_per_a = raw * (10.0 ** (decA - decB))   # human B per A
            return 1.0 / b_per_a if b_per_a else None
        return raw * (10.0 ** (decB - decA))          # A=token1, B=token0 -> A per B
    except Exception:
        return None


def _effective(pool, toks, snap, tok):
    """Resolve (r_a, r_b, price_source, data_note) in HUMAN units for a pool that
    trades `tok` (tok is either token_a or token_b). Returns (None, None, ...).
    - V1: both reserves from live REST (snapshot fallback) -- already consistent.
    - V2: REST amountA/B ratios are stale for CL pools, so take the in/out reserve
      magnitude from REST and force the ratio to the live tick (single-tick
      constant-product approximation)."""
    ver = (pool or {}).get("version")
    ta, tb = pool.get("token_a"), pool.get("token_b")
    if tok not in (ta, tb):
        return None, None, "token not in pool", None
    r_a, r_b, src, note = _res_units(pool, toks, snap, ta, tb)
    if ver == "v2":
        price = _v2_price_a_per_b(pool)
        if price and price > 0:
            # r_b = tokenB reserve (magnitude from REST); r_a = r_b * (A per B)
            if r_b and r_b > 0:
                return r_b * price, r_b, \
                    "V2: price from live tick (sqrtRatioX96), reserve magnitude from REST (single-tick approx)", note
            if r_a and r_a > 0:
                return r_a, r_a / price, \
                    "V2: price from live tick (sqrtRatioX96), reserve magnitude from REST (single-tick approx)", note
        return None, None, "no V2 price/reserve", \
            note or "V2 REST reserves unreliable and no usable sqrtRatioX96"
    # V1 (or unknown): use both reserves as-is
    if not (r_a and r_b and r_a > 0 and r_b > 0):
        return None, None, src or "no reserves", note
    return r_a, r_b, src, note


def _quote_buy(usd_in, r_in, r_out, price_in, price_out, fee):
    """Constant-product buy: pay `usd_in` of the in-token, receive the out-token
    from a (r_in, r_out) book. Returns (quote_dict_or_None, error_or_None)."""
    if not (r_in and r_in > 0 and r_out and r_out > 0 and price_in and price_out):
        return None, "no usable reserves or price"
    amt_in = usd_in / price_in
    amt_in_after = amt_in * (1.0 - fee)
    out = r_out * amt_in_after / (r_in + amt_in_after)
    spot = r_out / r_in
    execp = out / amt_in_after
    impact_pct = max(0.0, (1.0 - execp / spot) * 100.0)
    return {"in_usd": round(usd_in, 2),
            "in_amount": round(amt_in, 6),
            "out_amount": round(out, 6),
            "out_usd": round(out * price_out, 4),
            "price_impact_pct": round(impact_pct, 4)}, None


def _max_buy_2pct(r_in, price_in, fee):
    """Largest in-USD buy whose price impact <= IMPACT_TARGET (constant product)."""
    if not (r_in and r_in > 0 and price_in):
        return None
    a_after = r_in * (IMPACT_TARGET / (1.0 - IMPACT_TARGET))
    return (a_after / (1.0 - fee)) * price_in


def _slippage(impact_pct):
    if impact_pct is None:
        return SLIP_FLOOR
    return round(max(SLIP_FLOOR, min(SLIP_CAP, impact_pct + 0.5)), 2)


def _base_asset_action(label, name):
    """HBAR/WHBAR is the base asset: not a tradeable meme, never quote it."""
    return {
        "kind": label,
        "tradeable": False,
        "is_base_asset": True,
        "instruction": "base asset: no swap needed",
        "steps": ["hold HBAR, or wrap 1:1 to WHBAR via %s if a pool needs it" % WHBAR_CONTRACT],
        "note": "HBAR/WHBAR (0.0.1456986) is the lane's base/quote asset, not a meme to buy; "
                "no max_buy / quote / slippage applies.",
    }


# ---------------- live pool discovery (only for extra pools) ----------------
def _fetch_pools(token):
    """Return a list of pool dicts (same shape as POOL_CACHE entries) for pools
    that trade `token`, from a fresh SaucerSwap /pools + /v2/pools fetch.
    60s TTL cache. Best-effort: returns [] on any failure (the primary pool is
    already in POOL_CACHE)."""
    now = time.time()
    if _fetch_pools._cache.get("ts") and now - _fetch_pools._cache["ts"] < _POOL_TTL:
        return [p for p in _fetch_pools._cache["pools"] if token in (p.get("token_a"), p.get("token_b"))]
    pools = []
    for ver, path in (("v1", "/pools"), ("v2", "/v2/pools")):
        try:
            import requests
            r = requests.get(SSWAP + path, timeout=20)
            if not r.ok:
                continue
            for p in r.json():
                ta, tb = p.get("tokenA") or {}, p.get("tokenB") or {}
                if ta.get("id") != token and tb.get("id") != token:
                    continue
                if ver == "v2":
                    ra, rb = p.get("amountA"), p.get("amountB")
                else:
                    ra, rb = p.get("tokenReserveA"), p.get("tokenReserveB")
                pools.append({"id": p.get("contractId"), "version": ver,
                              "token_a": ta.get("id"), "token_b": tb.get("id"),
                              "fee": p.get("fee"), "ta": ta, "tb": tb,
                              "res_a": ra, "res_b": rb, "sqrtRatioX96": p.get("sqrtRatioX96")})
        except Exception:
            pass
    _fetch_pools._cache = {"ts": now, "pools": pools}
    return [p for p in pools if token in (p.get("token_a"), p.get("token_b"))]


def _cand_pools(token, primary, c):
    """Routes to quote = the token's WHBAR-paired pools (the single-hop
    "buy with your HBAR" routes), primary first. This is what the user means by
    'it trades on both V1 0.0.1461945 and V2 0.0.3951117'. If the token's
    deepest (primary) pool is NOT WHBAR-paired, quote that pool alone (its own
    route) instead of forcing it into a WHBAR-out_USD comparison."""
    live = _fetch_pools(token)
    if primary and primary.get("id") and WHBAR not in (primary.get("token_a"), primary.get("token_b")):
        return [primary]
    whbar = [p for p in live if p.get("id") and WHBAR in (p.get("token_a"), p.get("token_b"))]
    live_by_id = {p["id"]: p for p in whbar}
    cands, seen = [], set()
    if primary and primary.get("id") and primary["id"] in live_by_id:
        cands.append(live_by_id[primary["id"]]); seen.add(primary["id"])
    for p in whbar:
        if p["id"] not in seen:
            cands.append(p); seen.add(p["id"])
    # primary in POOL_CACHE but not in the live fetch (edge): fall back to it
    if not cands and primary and primary.get("id"):
        cands.append(primary)
    return cands


def _route_label(p):
    if not p or not p.get("token_a"):
        return p.get("id")
    ver = p.get("version")
    return "%s %s" % (ver, p["id"])


def _tradeable(label, name, tok, pool, toks, snap, c):
    cands = _cand_pools(tok, pool, c)
    if not cands:
        return {"kind": label, "tradeable": True,
                "instruction": "no primary-pool data to size a trade; treat as no-trade",
                "quote_100usd": None, "quote_error": "no primary pool",
                "max_buy_usd_2pct": None, "suggested_slippage_pct": SLIP_FLOOR,
                "thin_pool": False}
    results = []
    for p in cands:
        ta, tb = p.get("token_a"), p.get("token_b")
        if tok not in (ta, tb):
            continue
        ver = p.get("version")
        fee = _fee_pct(p)
        r_a, r_b, src, note = _effective(p, toks, snap, tok)
        out_is_a = (tok == ta)
        r_in = (r_b if out_is_a else r_a)
        r_out = (r_a if out_is_a else r_b)
        in_tok = tb if out_is_a else ta
        price_in = (toks.get(in_tok) or {}).get("priceUsd") or 0
        price_out = (toks.get(tok) or {}).get("priceUsd") or 0
        quote, qerr = _quote_buy(100.0, r_in, r_out, price_in, price_out, fee) if r_a else (None, note or src or "no reserves")
        maxbuy = _max_buy_2pct(r_in, price_in, fee) if r_in else None
        impact = quote["price_impact_pct"] if quote else None
        slip = _slippage(impact)
        results.append({
            "poolId": p.get("id"), "poolVersion": ver, "route": _route_label(p),
            "fee_pct": round(fee * 100, 3), "quote": quote, "quote_error": qerr,
            "in_tok": in_tok, "max_buy_usd_2pct": round(maxbuy, 2) if maxbuy else None,
            "suggested_slippage_pct": slip, "price_source": src, "note": note,
        })
    if not results:
        return {"kind": label, "tradeable": True,
                "instruction": "token not found in a tradable pool; treat as no-trade",
                "quote_100usd": None, "quote_error": "token not in primary pool",
                "max_buy_usd_2pct": None, "suggested_slippage_pct": SLIP_FLOOR,
                "thin_pool": False}

    ok = [r for r in results if r["quote"]]
    chosen = max(ok, key=lambda r: r["quote"]["out_usd"]) if ok else None
    all_pools = {r["poolId"]: r for r in results}
    if chosen:
        winner = next(r for r in results if r["poolId"] == chosen["poolId"])
        other = next((r for r in results if r["poolId"] != chosen["poolId"]), None)
        if other:
            why = "%s wins on $100 out_USD (%s vs %s)" % (
                winner["route"], (chosen["quote"] or {}).get("out_usd"),
                (other["quote"] or {}).get("out_usd"))
            if winner["quote_error"] is None and other["quote_error"]:
                why += " (%s had no quote: %s)" % (other["route"], other["quote_error"])
        else:
            why = "single pool"
        action = {
            "kind": label, "tradeable": True,
            "venue": "SaucerSwap " + ("V2" if winner["poolVersion"] == "v2" else "V1"),
            "router": V2_ROUTER if winner["poolVersion"] == "v2" else V1_ROUTER,
            "poolId": winner["poolId"], "poolVersion": winner["poolVersion"],
            "fee_pct": winner["fee_pct"], "tokenId": tok, "tokenSymbol": name,
            "route": winner["route"], "chosen_route_reason": why,
            "all_pools_quoted": {k: {"route": v["route"], "poolId": v["poolId"],
                                      "quote_100usd": v["quote"], "quote_error": v["quote_error"],
                                      "max_buy_usd_2pct": v["max_buy_usd_2pct"],
                                      "price_source": v["price_source"],
                                      "note": v["note"]} for k, v in sorted(all_pools.items())},
            "quote_100usd": winner["quote"], "quote_error": winner["quote_error"],
            "max_buy_usd_2pct": winner["max_buy_usd_2pct"],
            "suggested_slippage_pct": winner["suggested_slippage_pct"],
            "thin_pool": bool(winner["max_buy_usd_2pct"] is not None
                              and winner["max_buy_usd_2pct"] < THIN_POOL_USD),
            "price_source": winner["price_source"],
        }
        if action["thin_pool"]:
            action["thin_pool_note"] = "thin pool: max $%.2f before price moves 2%%" % winner["max_buy_usd_2pct"]
        action["steps"] = _steps_for(name, tok, winner["in_tok"], winner)
    else:
        # no pool produced a quote
        first = results[0]
        action = {"kind": label, "tradeable": True,
                  "instruction": "insufficient pool data to size a trade",
                  "venue": "SaucerSwap " + ("V2" if first["poolVersion"] == "v2" else "V1"),
                  "router": V2_ROUTER if first["poolVersion"] == "v2" else V1_ROUTER,
                  "poolId": first["poolId"], "poolVersion": first["poolVersion"],
                  "fee_pct": first["fee_pct"], "tokenId": tok, "tokenSymbol": name,
                  "route": first["route"], "quote_100usd": None,
                  "quote_error": first["quote_error"] or "no pool produced a quote",
                  "max_buy_usd_2pct": None, "suggested_slippage_pct": SLIP_FLOOR,
                  "thin_pool": False, "price_source": first["price_source"]}
    if label == "WAIT":
        action["watch"] = "a positive Petty Larceny shape on the next refresh (readings recompute every cycle)"
        action["trigger"] = ("label flips to HOT / HOT_STRETCHED / COOLING: "
                             "HOT = Wake+/Pace+ + Continuation+ (no Ext/Exh/Fade); "
                             "COOLING = Short-Term-Fade+ without Exhaustion+; "
                             "HOT_STRETCHED = Extension+ with momentum. Enter only then, sized by max_buy_usd_2pct.")
    elif label == "HOT_STRETCHED":
        action["do_not_chase"] = True
        action["pullback_level"] = {"note": "OVERHEATED shape (Extension+). Do not buy the top; wait for a pullback before re-entry.",
                                    "heuristic_pct_from_peak": 15,
                                    "say": "re-entry only after price pulls back ~15% from the recent peak AND Extension+ cools (no fresh Extension+ on the next cycle). Heuristic, not a locked threshold."}
    elif label == "COOLING":
        action["note"] = "HEALTHY_CONSOLIDATION (Short-Term-Fade+ without Exhaustion+). A buy zone is forming; size by max_buy_usd_2pct."
    elif label == "HOT":
        action["note"] = "SUPPORTED_MOMENTUM. Momentum present; size strictly by max_buy_usd_2pct, do not over-size."
    return action


def _steps_for(name, tok, in_tok, winner):
    router = V2_ROUTER if winner["poolVersion"] == "v2" else V1_ROUTER
    ver = winner["poolVersion"]
    if in_tok == WHBAR:
        in_name = "WHBAR"
        steps = [
            "Associate %s (%s) and WHBAR (%s) to your account." % (name, tok, WHBAR),
            "If holding native HBAR, wrap native HBAR -> WHBAR %s via the wrapper contract %s (1:1)." % (WHBAR, WHBAR_CONTRACT),
            "Approve WHBAR to the %s router (%s)." % (ver, router),
            "Swap WHBAR -> %s in pool %s via %s; slippage <= %s%%. HubX is read-only; you execute." % (name, winner["poolId"], router, winner["suggested_slippage_pct"]),
        ]
    else:
        in_name = (in_tok or "?")
        steps = [
            "Associate %s (%s) and %s (%s) to your account." % (name, tok, in_name, in_tok),
            "Approve %s to the %s router (%s)." % (in_name, ver, router),
            "Swap %s -> %s in pool %s via %s; slippage <= %s%%. HubX is read-only; you execute." % (in_name, name, winner["poolId"], router, winner["suggested_slippage_pct"]),
        ]
    return steps


def build_action(label, name, tok, pool, toks, snap, trust, treason, c=None):
    """Build the action object for one verdict. Returns None for NO_DATA.
    Never raises: any internal error degrades to a minimal no-trade action."""
    try:
        if label == "NO_DATA":
            return None
        if tok == WHBAR:
            return _base_asset_action(label, name)
        if label == "UNTRUSTED":
            return {"kind": "UNTRUSTED", "tradeable": False,
                    "instruction": "don't buy",
                    "failing_trust_check": treason,
                    "note": "Trust check FAILED. No action taken; HubX never executes. Re-check only if the failing evidence is resolved."}
        if label == "COOLED":
            return {"kind": "COOLED", "tradeable": False,
                    "instruction": "no new position",
                    "if_holding": "take profit / tighten stops",
                    "note": "EXHAUSTED shape (Exhaustion+ with no Continuation+/Pace+). Momentum spent; do not open, reduce if holding."}
        return _tradeable(label, name, tok, pool, toks, snap, c)
    except Exception as e:  # never break the cycle
        return {"kind": label, "tradeable": False, "instruction": "no-trade",
                "action_error": repr(e)}


_fetch_pools._cache = {}


# ---------------- standalone (verify / backfill) ----------------
def _standalone(verdicts_path):
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    pools = {}
    for r in c.execute("SELECT id, version, token_a, token_b, fee FROM pools"):
        pools[r["id"]] = dict(r)
    toks = {}
    for r in c.execute("SELECT id, symbol, decimals, price_usd FROM tokens"):
        toks[r["id"]] = {"symbol": r["symbol"], "decimals": r["decimals"], "priceUsd": r["price_usd"]}
    prim = {r["token_id"]: r["pool_id"] for r in c.execute("SELECT token_id, pool_id FROM primary_pool")}
    trust = {}
    for r in c.execute("SELECT token_id, admin_keys_flagged, top10_pct, top10_flagged, holders_complete FROM trust_checks"):
        trust[r["token_id"]] = dict(r)

    def _trust(t):
        row = trust.get(t)
        if not row:
            return "UNRESOLVED", "no trust evidence yet"
        if row.get("admin_keys_flagged") or row.get("top10_flagged"):
            return "FAILED", "trust flag set"
        if not row.get("holders_complete"):
            return "UNRESOLVED", "scan incomplete"
        return "TRUSTED", "ok"

    with open(verdicts_path) as f:
        verdicts = json.load(f)
    vby = {v.get("asset"): v for v in verdicts if v.get("asset") != "none"}
    for tok, pid in prim.items():
        sym = (toks.get(tok) or {}).get("symbol")
        if sym not in vby:
            continue
        v = vby[sym]
        p = pools.get(pid, {})
        # primary pool for the builder must have REST reserves + ta/tb: fetch live
        live = next((x for x in _fetch_pools(tok) if x["id"] == pid), None)
        p_pool = live or dict(p)
        snap = c.execute("SELECT ts, price_usd, reserve_a_usd, reserve_b_usd, pool_id "
                         "FROM snapshots WHERE token_id=? AND pool_id=? AND price_usd>0 "
                         "ORDER BY ts DESC LIMIT 1", (tok, pid)).fetchone()
        snap = tuple(snap) if snap else None
        tstat, treas = _trust(tok)
        act = build_action(v["label"], sym, tok, p_pool, toks, snap, tstat, treas, c=c)
        print("===== %s | %s =====" % (sym, v["label"]))
        print(json.dumps(act, indent=2))


if __name__ == "__main__":
    import sys
    vp = os.path.join(OUT_DIR, "verdicts.json")
    mode = sys.argv[1] if len(sys.argv) > 1 else "--check"
    _standalone(vp)
    if mode != "--write":
        print("\nchecked (no file writes)")
