"""ACTIONS: what a trader could do with each verdict (read-only advice; HubX never executes).

Tradeable labels (HOT, HOT_STRETCHED, COOLING, WAIT) get a live Uniswap Trading API quote; COOLED / UNTRUSTED get a
stance without a quote; NO_DATA gets no action (null) and a reason. Verdicts, gates and thresholds are not changed here:
the trigger and pullback texts only restate the existing verdict rules with the current readings."""
import math
import readings, trackrecord, uniswap_api
from common import WETH
from uniswap_api import QuoteError

TRADEABLE = ("HOT", "HOT_STRETCHED", "COOLING", "WAIT")
THIN_MAX_BUY = 500           # spec: thin_pool true when the 2%-impact size is under $500
COST_WARN = 0.03             # spec: warn when gas + fees exceed 3% of a $100 trade
EXT_THR, WAKE_H, WAKE_R, CONT_THR = 0.15, 0.50, 0.16, 0.30     # existing verdict thresholds (readings.py)


def _usd(x):
    if x is None:
        return "?"
    if x >= 1000:
        return f"${x / 1000:,.1f}k".replace(".0k", "k")
    return f"${x:,.2f}" if x < 10 else f"${x:,.0f}"


def pullback_level(ext):
    """Price below which Extension stops reading positive (E < 0.15) at the current rise time and flow:
    E = d(D)^1.4 * v^0.7 * (1 + 0.5q) * (1 + 0.1m), D = ln(price / base)."""
    if not ext or ext.get("status") != "OK" or not ext.get("base_price"):
        return None
    k = (ext["v"] ** 0.7) * (1 + 0.5 * ext["q"]) * (1 + 0.10 * ext["reset"])
    if k <= 0:
        return None
    d_star = (EXT_THR / k) ** (1 / 1.4)
    pts = readings.D_LAD
    if d_star >= pts[-1][1]:
        return None
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if y0 <= d_star <= y1 and y1 > y0:
            D = x0 + (x1 - x0) * (d_star - y0) / (y1 - y0)
            return ext["base_price"] * math.exp(D)
    return None


def wait_trigger(r):
    """What would turn this WAIT into HOT, in words only (no reading values or gates in outputs)."""
    w, c, e = r.get("wake") or {}, r.get("continuation") or {}, r.get("exhaustion") or {}
    if c.get("status") != "OK" and w.get("status") != "OK":
        return "needs more trading before momentum can be read; turns HOT if the token wakes up or buying continues"
    if (c.get("status") == "OK" and c.get("positive")) or (w.get("status") == "OK" and w.get("positive")):
        return "momentum is there; turns HOT once the move shows no exhaustion"
    tail = "" if e.get("status") == "OK" else ", once exhaustion can be read"
    return "turns HOT if continuation strengthens or the token wakes up, without exhaustion or a stretched price" + tail


def _venue(ep):
    return "PancakeSwap v3" if ep["protocol"] == "pcs_v3" else "Uniswap"


def _app_link(ep, inp):
    t = ep["token"]
    if ep["protocol"] == "pcs_v3":
        return f"https://pancakeswap.finance/swap?chain=eth&inputCurrency={'ETH' if inp == 'ETH' else uniswap_api.USDC}&outputCurrency={t}"
    return f"https://app.uniswap.org/swap?chain=mainnet&inputCurrency={'ETH' if inp == 'ETH' else uniswap_api.USDC}&outputCurrency={t}"


def _route_vs_main(q, main_pool):
    mp = main_pool.lower()
    paths = q["route"]
    share = sum(p["share"] for p in paths if any(h["address"] == mp for h in p["hops"]))
    pools = sorted({h["address"] for p in paths for h in p["hops"]})
    hooked = sorted({f"{h['address'][:10]}… hook {h['hooks']}" for p in paths for h in p["hops"]
                     if h.get("type") == "v4-pool" and h.get("hooks") and int(h["hooks"], 16)})
    return {"route_pools": pools, "uses_main_pool": share > 0, "share_through_main_pool": round(share, 4),
            "hooked_v4_pools": hooked,
            "summary": " + ".join(f"{int(p['share'] * 100)}% " + " > ".join(
                f"{h['type']}{'/' + str(h['fee']) if h.get('fee') is not None else ''} {h['address'][:10]}" for h in p["hops"])
                for p in paths)}


def hot_note(conn):
    """HOT note from the signal-exit track record: exit on HubX's cooling flags, with the measured typical hold."""
    hold = trackrecord.typical_hold_min(conn, "HOT")
    base = ("short-term momentum: exit when HubX flags cooling (label turns COOLING, COOLED, UNTRUSTED or NO_DATA, or exhaustion, "
            "fade, drying buying or a liquidity drop shows)")
    if hold:
        h = f"~{max(5, int(round(hold / 5.0)) * 5)} min" if hold < 90 else f"~{round(hold / 60.0, 1):g} h"
        base += f"; typical hold {h}"
    rot = rotation_suggestion()
    if rot:
        base += f"; suggested rotation (backtest, net of costs): {rot}"
    return base + "; don't hold past the exit; keep size within the max buy"


def rotation_suggestion():
    """Suggested quick rotation from the one-off rotation test (out/rotation_test.json), only if it was clearly
    positive after costs; None otherwise."""
    try:
        import rotation
        return rotation.suggestion()
    except Exception:
        return None


def build(conn, ep, label, reason, r, trust, price_usd, now):
    """Returns (action or None, action_status)."""
    main_pool = {"pool": ep["pool"], "venue": ep["protocol"], "quote": ep["quote_symbol"]}
    if label == "NO_DATA":
        return None, f"no action: NO_DATA ({reason})"
    if label == "UNTRUSTED":
        return {"stance": "dont_buy", "failing_check": trust, "venue": _venue(ep), "main_pool": main_pool, "quote": None}, "ok"
    if label == "COOLED":
        return {"stance": "no_new_position", "if_holding": "take profit / tighten the stop", "why": reason,
                "venue": _venue(ep), "main_pool": main_pool, "price_usd": price_usd, "quote": None}, "ok"
    a = {"venue": _venue(ep), "main_pool": main_pool, "price_usd": price_usd}
    if label == "HOT":
        a.update(stance="entry_candidate", note=hot_note(conn), track_record=trackrecord.summary(conn, "HOT"))
    elif label == "COOLING":
        a.update(stance="no_adds", note="buying is fading while the trend holds: no new adds; holders tighten stops")
    elif label == "WAIT":
        a.update(stance="watch", trigger=wait_trigger(r))
    else:
        lvl = pullback_level(r.get("extension"))
        a.update(stance="dont_chase", pullback_level_usd=lvl,
                 note=(f"stretched: don't chase; wait for a pullback to about {_usd(lvl)}, where the stretch eases"
                       if lvl else "stretched: don't chase; wait for the stretch to ease"))
    if ep["token"] == WETH:
        a.update(quote=None, quote_error="benchmark asset (ETH) is the quote input; not quoted")
        return a, "ok"
    try:
        sec = conn.execute("SELECT buy_tax FROM security_cache WHERE token=?", (ep["token"],)).fetchone()
        q, cached = uniswap_api.quote_token(conn, ep, label, price_usd, now, float(sec[0]) if sec and sec[0] else 0.0)
    except QuoteError as e:
        a.update(quote=None, quote_error=str(e)[:200])
        return a, "ok"
    if q.get("status") != "OK":
        a.update(quote={"input": q.get("input"), "quote_100usd": q.get("quote_100usd")}, quoted_at=q["ts"], from_cache=cached,
                 max_buy_usd_2pct=None, max_buy_note=f"UNRESOLVED: {q.get('why')}", thin_pool=None,
                 suggested_slippage_pct=None, steps=None)
        return a, "ok"
    rv = _route_vs_main(q["quote_1000usd"], ep["pool"])
    mx = q["max_buy_usd_2pct"]
    q100 = q["quote_100usd"]
    gas = q100.get("gas_usd")
    fee_imp = q100.get("cost_vs_mid_pct")         # % of $100 = USD; priced at the quote's own mid snapshot
    cost = ((gas or 0) + max(0.0, fee_imp or 0)) / 100 if gas is not None else None
    a.update(
        quote={k: q.get(k) for k in ("input", "quote_100usd", "quote_1000usd", "ladder", "buy_tax_pct", "fixed_offset_pct",
                                     "mid_price_usd", "basis", "router")},
        quoted_at=q["ts"], from_cache=cached, route=rv,
        route_note=("API route goes through our main pool" if rv["uses_main_pool"] else
                    "API route does not use our main pool"),
        max_buy_usd_2pct=mx, max_buy_note=q["max_buy_note"],
        suggested_slippage_pct=q["suggested_slippage_pct"],
        thin_pool=(mx < THIN_MAX_BUY) if mx is not None else None,
        steps=([] if q["input"] == "ETH" else
               [f"approve USDC to Permit2 {uniswap_api.PERMIT2} (one-time), then sign the Permit2 permit"]) +
              [("no approval needed: native ETH in" if q["input"] == "ETH" else "approval needed before the swap"),
               f"swap on the Uniswap app: {_app_link(ep, q['input'])}" if ep["protocol"] != "pcs_v3" else
               f"main pool is PancakeSwap v3: {_app_link(ep, q['input'])} (the Uniswap quote above routes Uniswap pools only)",
               f"or build the swap with Trading API /swap from this quote; it executes via Universal Router {q['router']}"],
        pre_trade_cost={"usd_100_trade": {"gas_usd": gas, "fees_and_impact_usd": round(fee_imp, 2) if fee_imp is not None else None,
                                          "total_pct": round(cost * 100, 2) if cost is not None else None}})
    if (q.get("fixed_offset_pct") or 0) > 1:
        a["cost_offset_warning"] = (f"every size costs about {q['fixed_offset_pct']:.1f}% more than our mid price beyond pool "
                                    f"fees and known tax (possible undisclosed transfer tax or price offset)")
    if rv["hooked_v4_pools"]:
        a["route_warning"] = ("API route uses a v4 pool with a custom hook (" + "; ".join(rv["hooked_v4_pools"]) +
                              "): hook logic is unverified, so check the route before trading")
    if a["thin_pool"]:
        a["thin_pool_warning"] = (f"thin pool: keep buys under ~{_usd(mx)}; larger buys move the price" if mx >= 5 else
                                  "thin pool: even very small buys move the price")
    if cost is not None and cost > COST_WARN:
        a["cost_warning"] = (f"pre-trade cost: gas {_usd(gas)} + fees/impact {_usd(max(0.0, fee_imp or 0))} = "
                             f"{cost * 100:.1f}% of a $100 trade")
    return a, "ok"
