#!/usr/bin/env python3
"""
Action layer for the Hedera meme lane (read-only).

Adds an `action` object to each verdict in out/verdicts.json WITHOUT touching
any verdict, gate, or trust rule. The poller calls build_action() from
write_verdicts(); it can also run standalone to verify on the live DB:

    .venv/bin/python meme_actions.py --check     # print actions, no file writes
    .venv/bin/python meme_actions.py --write     # enrich out/verdicts.json in place

METHOD (documented, per user spec 2026-12-05):
  - Buy price impact + max-size come from the pool's LIVE reserves via constant
    product, using the reserves the poller already holds (SaucerSwap REST
    amountA/B in POOL_CACHE, or the latest snapshot USD reserves / price as a
    fallback). NO JSON-RPC quoter (it 429s) and NO mirror /contracts/call slot0
    read (also flaky) -- so a single-tick approximation is used: for V2 we treat
    the factory-reported reserves as the constant-product book. This slightly
    under/over-states true V2 impact but is a safe, no-extra-I/O estimate.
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
WHBAR = "0.0.1456986"            # WHBAR token (the lane's base/quote asset)
V1_ROUTER = "0.0.3045981"        # SaucerSwap V1 Router
V2_ROUTER = "0.0.3949434"        # SaucerSwap V2 SwapRouter
WHBAR_HELPER = "0.0.5808826"     # WhbarHelper (native HBAR <-> WHBAR, 1:1)
FEE_DEFAULT = 0.003              # 0.30% (V1 / unknown fee)
THIN_POOL_USD = 500.0            # warn (never block) below this max 2%-impact buy
IMPACT_TARGET = 0.02             # 2% price impact
SLIP_FLOOR = 0.5                 # suggested slippage floor, percent
SLIP_CAP = 5.0


def _fee_pct(pool):
    f = (pool or {}).get("fee") or 0
    p = f / 1_000_000.0
    return p if p > 0 else FEE_DEFAULT


def _res_units(pool, toks, snap, ta_id, tb_id):
    """Return (reserve_a_units, reserve_b_units, source) for the pool.
    Prefer live REST reserves (token units); fall back to snapshot USD / price."""
    if pool:
        ra, rb = pool.get("res_a"), pool.get("res_b")
        if ra and rb and ra > 0 and rb > 0:
            # ss_pools stores RAW token units; convert to human units like pool_liq_usd.
            da = (pool.get("ta") or {}).get("decimals") or 0
            db = (pool.get("tb") or {}).get("decimals") or 0
            return ra / (10 ** da), rb / (10 ** db), "SaucerSwap REST reserves (live)"
    pa = (toks.get(ta_id) or {}).get("priceUsd") or 0
    pb = (toks.get(tb_id) or {}).get("priceUsd") or 0
    if snap and snap[2] and snap[3] and pa and pb:
        return (snap[2] / pa, snap[3] / pb, "snapshot USD reserves / price (approx)")
    return None, None, "no reserves available"


def _quote_buy(usd_in, r_in, r_out, price_in, price_out, fee):
    """Constant-product buy: pay `usd_in` of the in-token, receive the out-token.
    Returns (quote_dict_or_None, error_or_None)."""
    if not (r_in and r_out and r_in > 0 and r_out > 0 and price_in and price_out):
        return None, "no usable reserves or price"
    amt_in = usd_in / price_in                 # in-token units
    amt_in_after = amt_in * (1.0 - fee)
    out = r_out * amt_in_after / (r_in + amt_in_after)
    spot = r_out / r_in                        # out-per-in at spot (token units)
    execp = out / amt_in_after
    impact_pct = max(0.0, (1.0 - execp / spot) * 100.0)
    return {"in_usd": round(usd_in, 2),
            "in_amount": round(amt_in, 6),
            "out_amount": round(out, 6),
            "out_usd": round(out * price_out, 4),
            "price_impact_pct": round(impact_pct, 4)}, None


def _max_buy_2pct(r_in, price_in, fee):
    """Largest in-USD buy whose price impact <= IMPACT_TARGET.
    For constant product, impact = a/(r_in+a) where a = amt_in_after, so
    a_max = r_in*(p/(1-p)); amt_in_before = a_max/(1-fee)."""
    if not (r_in and r_in > 0 and price_in):
        return None
    a_after = r_in * (IMPACT_TARGET / (1.0 - IMPACT_TARGET))
    amt_in = a_after / (1.0 - fee)
    return amt_in * price_in


def _slippage(impact_pct):
    if impact_pct is None:
        return SLIP_FLOOR
    return round(max(SLIP_FLOOR, min(SLIP_CAP, impact_pct + 0.5)), 2)


def _tradeable(label, name, tok, pool, toks, snap, trust, treason):
    ver = (pool or {}).get("version")
    if not ver or not pool:
        return {"kind": label, "tradeable": True,
                "instruction": "no primary-pool data to size a trade; treat as no-trade",
                "quote_100usd": None, "quote_error": "no primary pool",
                "max_buy_usd_2pct": None, "suggested_slippage_pct": SLIP_FLOOR,
                "thin_pool": False}
    router = V2_ROUTER if ver == "v2" else V1_ROUTER
    venue = "SaucerSwap " + ("V2" if ver == "v2" else "V1")
    fee = _fee_pct(pool)
    ta, tb = pool.get("token_a"), pool.get("token_b")
    if tok not in (ta, tb):
        return {"kind": label, "tradeable": True,
                "instruction": "token not found in its primary pool; treat as no-trade",
                "quote_100usd": None, "quote_error": "token not in primary pool",
                "max_buy_usd_2pct": None, "suggested_slippage_pct": SLIP_FLOOR,
                "thin_pool": False}
    out_is_a = (tok == ta)
    in_tok = tb if out_is_a else ta
    r_a, r_b, src = _res_units(pool, toks, snap, ta, tb)
    if r_a is None:
        a = {"kind": label, "tradeable": True, "venue": venue, "router": router,
             "poolId": pool.get("id"), "poolVersion": ver,
             "fee_pct": round(fee * 100, 3), "tokenId": tok, "tokenSymbol": name,
             "instruction": "insufficient reserve data to size a trade",
             "quote_100usd": None, "quote_error": src, "max_buy_usd_2pct": None,
             "suggested_slippage_pct": SLIP_FLOOR, "thin_pool": False,
             "price_source": src}
        return a
    r_out = r_a if out_is_a else r_b
    r_in = r_b if out_is_a else r_a
    price_in = (toks.get(in_tok) or {}).get("priceUsd") or 0
    price_out = (toks.get(tok) or {}).get("priceUsd") or 0

    quote, qerr = _quote_buy(100.0, r_in, r_out, price_in, price_out, fee)
    maxbuy = _max_buy_2pct(r_in, price_in, fee)
    impact = quote["price_impact_pct"] if quote else None
    slip = _slippage(impact)
    in_name = (toks.get(in_tok) or {}).get("symbol") or in_tok

    if in_tok == WHBAR:
        route = "native HBAR -> WHBAR -> %s" % name
        steps = [
            "Associate %s (%s) and WHBAR (%s) to your account." % (name, tok, WHBAR),
            "If holding native HBAR, wrap native HBAR -> WHBAR %s via WhbarHelper %s (1:1)." % (WHBAR, WHBAR_HELPER),
            "Approve WHBAR to the %s router (%s)." % (ver, router),
            "Swap WHBAR -> %s in pool %s via %s; slippage <= %s%%. HubX is read-only; you execute." % (name, pool.get("id"), router, slip),
        ]
    else:
        route = "%s -> %s" % (in_name, name)
        steps = [
            "Associate %s (%s) and %s (%s) to your account." % (name, tok, in_name, in_tok),
            "Approve %s to the %s router (%s)." % (in_name, ver, router),
            "Swap %s -> %s in pool %s via %s; slippage <= %s%%. HubX is read-only; you execute." % (in_name, name, pool.get("id"), router, slip),
        ]

    action = {
        "kind": label, "tradeable": True, "venue": venue, "router": router,
        "poolId": pool.get("id"), "poolVersion": ver, "fee_pct": round(fee * 100, 3),
        "tokenId": tok, "tokenSymbol": name, "quoteToken": in_tok,
        "route": route, "steps": steps,
        "max_buy_usd_2pct": round(maxbuy, 2) if maxbuy else None,
        "quote_100usd": quote, "quote_error": qerr,
        "suggested_slippage_pct": slip,
        "thin_pool": bool(maxbuy is not None and maxbuy < THIN_POOL_USD),
        "price_source": src,
        "note": "V2/V1 impact via constant-product on live pool reserves (single-tick approximation); no JSON-RPC/mirror slot0 read.",
    }
    if maxbuy is not None and maxbuy < THIN_POOL_USD:
        action["thin_pool_note"] = "thin pool: max $%.2f before price moves 2%%" % maxbuy

    if label == "WAIT":
        action["watch"] = "a positive Petty Larceny shape on the next refresh (readings recompute every cycle)"
        action["trigger"] = ("label flips to HOT / HOT_STRETCHED / COOLING: "
                             "HOT = Wake+/Pace+ + Continuation+ (no Ext/Exh/Fade); "
                             "COOLING = Short-Term-Fade+ without Exhaustion+; "
                             "HOT_STRETCHED = Extension+ with momentum. Enter only then, sized by max_buy_usd_2pct.")
    elif label == "HOT_STRETCHED":
        action["do_not_chase"] = True
        action["pullback_level"] = {
            "note": "OVERHEATED shape (Extension+). Do not buy the top; wait for a pullback before re-entry.",
            "heuristic_pct_from_peak": 15,
            "say": "re-entry only after price pulls back ~15% from the recent peak AND Extension+ cools (no fresh Extension+ on the next cycle). Heuristic, not a locked threshold."}
    elif label == "COOLING":
        action["note"] = ("HEALTHY_CONSOLIDATION (Short-Term-Fade+ without Exhaustion+). "
                          "A buy zone is forming; size by max_buy_usd_2pct.")
    elif label == "HOT":
        action["note"] = "SUPPORTED_MOMENTUM. Momentum present; size strictly by max_buy_usd_2pct, do not over-size."
    return action


def build_action(label, name, tok, pool, toks, snap, trust, treason):
    """Build the action object for one verdict. Returns None for NO_DATA.
    Never raises: any internal error degrades to a minimal no-trade action."""
    try:
        if label == "NO_DATA":
            return None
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
        # HOT / HOT_STRETCHED / COOLING / WAIT
        return _tradeable(label, name, tok, pool, toks, snap, trust, treason)
    except Exception as e:  # never break the cycle
        return {"kind": label, "tradeable": False, "instruction": "no-trade",
                "action_error": repr(e)}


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
    for r in c.execute("SELECT token_id, admin_keys_flagged, top10_pct, top10_flagged, holders_complete, notes, supply_key_kind, supply_holder FROM trust_checks"):
        trust[r["token_id"]] = dict(r)

    def _trust(t):
        row = trust.get(t)
        if not row:
            return "UNRESOLVED", "no trust evidence yet"
        fails = []
        if row.get("admin_keys_flagged"):
            fails.append("admin key on plain account: %s" % row["admin_keys_flagged"])
        if row.get("top10_flagged"):
            fails.append("top-10 large accounts = %.1f%% of account-held supply" % (row.get("top10_pct") or 0))
        if fails:
            return "FAILED", "; ".join(fails)
        if not row.get("holders_complete"):
            return "UNRESOLVED", "large-holder scan incomplete"
        return "TRUSTED", "trust ok"

    with open(verdicts_path) as f:
        verdicts = json.load(f)
    vby = {v.get("asset"): v for v in verdicts if v.get("asset") != "none"}

    out = []
    for tok, pid in prim.items():
        sym = (toks.get(tok) or {}).get("symbol")
        if sym not in vby:
            continue
        v = vby[sym]
        p = pools.get(pid, {})
        snap = c.execute("SELECT ts, price_usd, reserve_a_usd, reserve_b_usd, pool_id "
                         "FROM snapshots WHERE token_id=? AND pool_id=? AND price_usd>0 "
                         "ORDER BY ts DESC LIMIT 1", (tok, pid)).fetchone()
        snap = tuple(snap) if snap else None
        tstat, treas = _trust(tok)
        act = build_action(v["label"], sym, tok, p, toks, snap, tstat, treas)
        out.append((v["asset"], v["label"], act))
        print("===== %s | %s =====" % (sym, v["label"]))
        print(json.dumps(act, indent=2))
    return out


if __name__ == "__main__":
    import sys
    vp = os.path.join(OUT_DIR, "verdicts.json")
    mode = sys.argv[1] if len(sys.argv) > 1 else "--check"
    results = _standalone(vp)
    if mode == "--write":
        with open(vp) as f:
            verdicts = json.load(f)
        amap = {a: act for (a, _l, act) in results}
        for v in verdicts:
            if v.get("asset") in amap:
                v["action"] = amap[v["asset"]]
        tmp = vp + ".tmp"
        with open(tmp, "w") as f:
            json.dump(verdicts, f, indent=2)
        os.replace(tmp, vp)
        print("\nwrote %s (%d actions)" % (vp, len(results)))
    else:
        print("\nchecked %d tokens (no file writes)" % len(results))
