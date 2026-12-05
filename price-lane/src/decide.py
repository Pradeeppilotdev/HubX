"""SPEC sections 6 and 8: decision table, hysteresis / confirmation / dwell, action blocks, market summary."""
import math
from datetime import datetime, timezone
from store import HOUR, MIN

ZONES = ("BUY_ZONE", "SHORT_ZONE")


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def px(x):
    """Display rounding only: 5 significant figures."""
    if x is None or x == 0:
        return x
    return round(x, max(0, 4 - int(math.floor(math.log10(abs(x))))))


def usd(x):
    return f"${x:,.0f}"


# ------------------------------------------------------------------ trade plan + quality gate (section 8, rev 2)
def plan(side, X, T):
    """Entry zone, invalidation (rev 2: trend line +/- 1.5 ATRd or last 4h swing +/- 0.25 ATR4h, whichever is tighter),
    targets, stop %, reward-to-t1 / risk from entry_mid, and the gate verdict."""
    tl, a, lo20, hi20 = X["tl"], X["atrd"], X["lo20"], X["hi20"]
    a4, sl, sh = X.get("atr4") or 0.0, X.get("swing_lo4"), X.get("swing_hi4")
    buf = T["inv_swing_atr4"] * a4  # entry zone is kept this far clear of the invalidation
    if side == "long":
        inv = tl - T["inv_tl_atr"] * a
        if sl is not None:
            inv = max(inv, sl - T["inv_swing_atr4"] * a4)
        lo, hi = max(tl - 1.0 * a, lo20, inv + buf), tl + 0.5 * a
        room = hi > lo
        hi = max(hi, lo)
        mid_e = (lo + hi) / 2
        t1, t2 = hi20, mid_e + 3.0 * a
        risk, reward, reward_t1 = mid_e - inv, t2 - mid_e, t1 - mid_e
    else:
        inv = tl + T["inv_tl_atr"] * a
        if sh is not None:
            inv = min(inv, sh + T["inv_swing_atr4"] * a4)
        lo, hi = tl - 0.5 * a, min(tl + 1.0 * a, hi20, inv - buf)
        room = hi > lo
        lo = min(lo, hi)
        mid_e = (lo + hi) / 2
        t1, t2 = lo20, max(mid_e - 3.0 * a, mid_e * 0.01)
        risk, reward, reward_t1 = inv - mid_e, mid_e - t2, mid_e - t1
    stop = risk / mid_e
    rr = reward / risk if risk > 0 else None          # gate (rev 3): reward to t2
    rr_t1 = reward_t1 / risk if risk > 0 else None   # t1 stays the take-50% level; reported only
    ok = room and rr is not None and rr >= T["min_rr"] and stop <= T["max_stop_pct"] / 100
    # entry that would pass the gate. t2 = E +/- 3 ATRd, so R:R to t2 >= k  <=>  |E - inv| <= 3 ATRd / k;
    # stop <= m  <=>  E <= inv / (1 - m) (long) or E >= inv / (1 + m) (short)
    k, m = T["min_rr"], T["max_stop_pct"] / 100
    e_need = min(inv + 3.0 * a / k, inv / (1 - m)) if side == "long" else max(inv - 3.0 * a / k, inv / (1 + m))
    return dict(lo=lo, hi=hi, mid=mid_e, inv=inv, t1=t1, t2=t2, stop=stop, rr=rr, rr_t1=rr_t1, ok=ok, e_need=e_need, room=room)


def gate_wait(side, P, X, ctx_txt):
    """BUY_ZONE / SHORT_ZONE that fails the trade-quality gate -> WAIT."""
    rr_txt = f"{P['rr']:.2f}" if P["rr"] is not None else "n/a (stop beyond entry)"
    reason = f"{ctx_txt}: setup valid, risk too wide (stop {P['stop'] * 100:.1f}%, R:R to t2 {rr_txt})"
    if not P["room"]:
        reason += "; no room between the entry zone and the invalidation"
    verb = "buy at <=" if side == "long" else "sell at >="
    watch = f"a limit {verb} {px(P['e_need'])} (R:R >= 1.5 to t2, stop <= 15% at {px(P['inv'])})"
    gap = abs(X["mark"] - P["e_need"]) / X["atrd"]
    return "WAIT", reason, False, {"fails": [("price", watch, P["e_need"], gap)], "gate": True,
                                      "gate_stop_pct": round(P["stop"] * 100, 3),
                                      "gate_rr": round(P["rr"], 3) if P["rr"] is not None else None}


# ------------------------------------------------------------------ decision table (first match wins)
def candidate(coin, X, pub, T):
    """Returns (label, reason, immediate, extra). `pub` = currently published label (for leave-buffers)."""
    if X.get("ctx_missing") or X["n_daily"] < T["min_daily_candles"]:
        return "NO_DATA", f"not enough history ({X['n_daily']} closed daily candles, need {T['min_daily_candles']})", True, {}
    tr, d, tl, a = X["trend"], X["dist"], X["tl"], X["atrd"]
    tags = X["tags"]
    tag_txt = ("; " + ", ".join(tags)) if tags else ""
    warm = [] if X["oi_ok"] else ["positioning data warming up"]
    warm_txt = ("; " + warm[0]) if warm else ""
    slope = f"{X['slope'] * 100:+.2f}%/day, tau {X['tau']:+.2f}"

    # 2. uptrend but longs blocked
    if tr == "UP" and X["long_block"]:
        return "AVOID", f"uptrend ({slope}) but crowded longs with rising OI and falling price: flush risk", True, {"why": "long_block"}

    if tr == "DOWN":
        s_lo, s_hi = (T["short_hold_lo"], T["short_hold_hi"]) if pub == "SHORT_ZONE" else (T["short_lo"], T["short_hi"])
        in_band = s_lo <= d <= s_hi
        # 3. SHORT_ZONE
        if not X["short_block"] and in_band and X["ok_short"] and not X["dg_short"]:
            P = plan("short", X, T)
            if not P["ok"]:
                return gate_wait("short", P, X, f"downtrend ({slope}), retesting the trend line ({d:+.2f} ATR)")
            return "SHORT_ZONE", (f"downtrend ({slope}), price retesting the trend line from below "
                                  f"({d:+.2f} ATR){tag_txt}{warm_txt}"), False, {}
        # 4. EXTENDED_DOWN
        ext_dn = T["extended_down_hold"] if pub == "EXTENDED_DOWN" else -T["extended_dist"]
        if d < ext_dn:
            return "EXTENDED_DOWN", f"downtrend ({slope}) but stretched {abs(d):.1f} ATR below trend: don't chase{tag_txt}", False, {}
        # 5. AVOID (anything else)
        if X["short_block"]:
            why = "short blocked: squeeze setup (shorts crowded, OI building, price flat)"
        elif X["dg_short"]:
            why = "short waits: " + X["dg_short"][0]
        elif not in_band:
            why = f"short needs a retest of the trend line ({d:+.2f} ATR, zone {T['short_lo']}..{T['short_hi']})"
        else:
            why = f"short waits: 4h still rising (t4 tau {X['t4']:+.2f})"
        # AVOID caused by the squeeze block publishes immediately (safety); plain downtrend AVOID is confirmed
        return "AVOID", f"downtrend ({slope}): no long; {why}{warm_txt}", bool(X["short_block"]), \
            {"why": "short_block" if X["short_block"] else "downtrend"}

    if tr == "UP":
        # 6. EXTENDED
        ext = T["extended_hold"] if pub == "EXTENDED" else T["extended_dist"]
        if d > ext:
            return "EXTENDED", f"uptrend ({slope}) but stretched {d:.1f} ATR above trend{tag_txt}", False, {}
        b_lo, b_hi = (T["buy_hold_lo"], T["buy_hold_hi"]) if pub == "BUY_ZONE" else (T["buy_lo"], T["buy_hi"])
        fails = []
        if d > b_hi:
            fails.append(("price", f"price {d:.2f} ATR above trend line, needs a pullback to <= {px(tl + b_hi * a)} (dist <= {b_hi})",
                          tl + b_hi * a, d - b_hi))
        elif d < b_lo:
            fails.append(("price", f"price {abs(d):.2f} ATR below trend line, needs to reclaim >= {px(tl + b_lo * a)} (dist >= {b_lo})",
                          tl + b_lo * a, b_lo - d))
        if X["pull"] < T["pullback_min"]:
            fails.append(("price", f"only {X['pull']:.2f} ATR off the 20d high, needs a pullback to <= {px(X['hi20'] - T['pullback_min'] * a)}",
                          X["hi20"] - T["pullback_min"] * a, T["pullback_min"] - X["pull"]))
        if not X["ok_long"]:
            fails.append(("timing", f"falling knife on 4h (t4 tau {X['t4']:+.2f}, needs >= {-T['timing_tau']})", None, 1.0))
        for g in X["dg_long"]:
            fails.append(("downgrade", g, None, 1.0))
        if not fails:
            P = plan("long", X, T)
            if not P["ok"]:
                return gate_wait("long", P, X, f"uptrend ({slope}), pulled back {X['pull']:.1f} ATR ({d:+.2f} ATR)")
            # 7. BUY_ZONE (+ when volume waking: reason text only)
            plus = " (BUY_ZONE+)" if X["wake"] else ""
            return "BUY_ZONE", (f"uptrend ({slope}), pulled back {X['pull']:.1f} ATR to the trend line "
                                f"({d:+.2f} ATR){plus}{tag_txt}{warm_txt}"), False, {}
        # 8. WAIT
        return "WAIT", f"uptrend ({slope}), but {fails[0][1]}{tag_txt}{warm_txt}", False, {"fails": fails}

    # 9. RANGE
    need = X["tau_enter"] - abs(X["tau"])
    return "WAIT", f"no clear trend ({slope}, needs |tau| >= {X['tau_enter']}){tag_txt}", False, \
        {"fails": [("trend", f"a 30-day trend to form (|tau| >= {X['tau_enter']}, now {abs(X['tau']):.2f})", None, 10 + need * 10)]}


# ------------------------------------------------------------------ action blocks (section 8)
def zone_action(coin, side, X, now, T):
    book, maj = X["book"], X["maj"]
    P = plan(side, X, T)
    lo, hi, inv, t1, t2, stop = P["lo"], P["hi"], P["inv"], P["t1"], P["t2"], P["stop"]
    if side == "long":
        size_k, trunc_k = "max_buy_usd_1pct", "buy_depth_truncated_1pct"
        steps = ["place limit buy inside entry_zone", f"stop at invalidation {px(inv)}",
                 f"take 50% at t1 {px(t1)}, rest at t2 {px(t2)} or trail below 4h swing lows"]
    else:
        size_k, trunc_k = "max_sell_usd_1pct", "sell_depth_truncated_1pct"
        steps = ["place limit sell inside entry_zone", f"stop at invalidation {px(inv)}",
                 f"take 50% at t1 {px(t1)}, rest at t2 {px(t2)} or trail above 4h swing highs"]
    tier_cap = T["lev_cap_major"] if maj else T["lev_cap_alt"]
    cap = max(1, min(math.floor(0.5 / stop) if stop > 0 else 1, int(X["max_lev"]), tier_cap))
    size = book.get(size_k, 0.0) if book.get("status") == "OK" else 0.0
    act = {"venue": "hyperliquid", "market": coin, "side": side,
           "entry_zone": [px(lo), px(hi)], "invalidation": px(inv), "targets": [px(t1), px(t2)],
           "stop_distance_pct": round(stop * 100, 3), "reward_to_t1_over_risk": round(P["rr_t1"], 3),
           "reward_to_t2_over_risk": round(P["rr"], 3),
           "max_size_usd_1pct": round(size, 2), "depth_truncated": bool(book.get(trunc_k, False)),
           "leverage_cap": cap, "suggested_leverage": min(cap, 3),
           "risk_note": f"<= 2% of account at risk if invalidation hits: size = 0.02*account / {stop:.4f}",
           "steps": steps, "issued_at": iso(now), "valid_until": iso(now + 24 * HOUR), "tags": []}
    if maj and book.get("status") == "OK":
        k = "max_buy_usd_0p5pct" if side == "long" else "max_sell_usd_0p5pct"
        act["max_size_usd_0p5pct"] = book.get(k)
    if book.get("status") != "OK":
        act["tags"].append("BOOK_UNAVAILABLE")
    if size < T["thin_book_usd"]:
        act["tags"].append("THIN")
        act["risk_note"] += f"; THIN: max {usd(size)} without moving price 1%"
    return act


def other_action(coin, label, X, extra, T):
    base = {"venue": "hyperliquid", "market": coin}
    if label == "WAIT":
        f = extra["fails"][0]
        a = dict(base, watch=f[1])
        if f[2] is not None:
            a["trigger_px"] = px(f[2])
        return a
    a = dict(base, instruction="no new position")
    m, at = X.get("mark"), X.get("atrd")
    if label == "NO_DATA":
        return None
    if label == "WARMING_UP" or at is None:
        a["if_holding"] = "no reading yet: keep your own stop"
    elif label == "EXTENDED":
        a["if_holding"] = f"longs: take partial; trail stop to {px(m - 1.5 * at)} (mark - 1.5 ATRd)"
    elif label == "EXTENDED_DOWN":
        a["if_holding"] = f"shorts: take partial; trail stop to {px(m + 1.5 * at)} (mark + 1.5 ATRd)"
    elif extra.get("why") == "long_block":
        a["if_holding"] = f"longs: cut or tighten stop to {px(m - 1.0 * at)} (mark - 1 ATRd): flush risk"
    else:
        sp = plan("short", X, T)["inv"]
        a["if_holding"] = (f"longs: against the trend, stop at {px(X['lo20'] - 0.25 * at)} (20d low - 0.25 ATRd); "
                           f"shorts: stop at {px(sp)} (section 8 short invalidation)")
    return a


# ------------------------------------------------------------------ hysteresis + publish
def publish(coin, X, st, now, T):
    pub = st.get("published")
    label, reason, immediate, extra = candidate(coin, X, pub["label"] if pub else None, T)
    imm = immediate  # NO_DATA and block-driven AVOID only

    def fresh(note):
        if label in ZONES:
            act = zone_action(coin, "long" if label == "BUY_ZONE" else "short", X, now, T)
        else:
            act = other_action(coin, label, X, extra, T)
        return {"label": label, "reason": reason, "action": act, "since": now, "confirmed_by": note, "extra": extra}

    if not pub:
        st["published"], st["pending"] = fresh("seed (first evaluation)"), None
    elif label == pub["label"]:
        st["pending"] = None
        pub["reason"], pub["extra"] = reason, extra
        if label in ZONES:  # an issued trade plan stays fixed until it expires
            if now >= pub["action"].get("valid_until_ms", pub["since"] + 24 * HOUR):
                pub["action"] = fresh("")["action"]
                pub["action"]["valid_until_ms"] = now + 24 * HOUR
        else:
            pub["action"] = other_action(coin, label, X, extra, T)
    else:
        pen = st.get("pending")
        cnt = pen["count"] + 1 if pen and pen["label"] == label else 1
        st["pending"] = {"label": label, "count": cnt, "reason": reason}
        dwell_ok = now - pub["since"] >= T["min_dwell_min"] * MIN or label in ("AVOID", "NO_DATA")
        if imm:
            st["published"], st["pending"] = fresh("immediate (safety)"), None
        elif cnt >= T["confirm_refreshes"] and dwell_ok:
            st["published"], st["pending"] = fresh(f"confirmed on {cnt} consecutive refreshes"), None
    p = st["published"]
    if p["label"] in ZONES and "valid_until_ms" not in p["action"]:
        p["action"]["valid_until_ms"] = p["since"] + 24 * HOUR
    shown_reason = p["reason"]
    if st.get("pending"):
        pen = st["pending"]
        held = "dwell" if now - p["since"] < T["min_dwell_min"] * MIN and pen["count"] >= T["confirm_refreshes"] else "confirmation"
        shown_reason += f" [held: {pen['label']} pending {pen['count']}/{T['confirm_refreshes']}, waiting on {held}]"
    action = p["action"]
    if action:
        action = {k: v for k, v in action.items() if k != "valid_until_ms"}
    hyst = {"published_since": iso(p["since"]), "confirmed_by": p["confirmed_by"], "candidate": label,
            "pending": st.get("pending") and {k: st["pending"][k] for k in ("label", "count")}}
    return p["label"], shown_reason, action, hyst, p.get("extra") or {}


# ------------------------------------------------------------------ market summary
def summary(verdicts, X_by, T, ts):
    from collections import Counter
    counts = dict(Counter(v["label"] for v in verdicts))
    out = {"generated_at": ts, "lane": "price", "chain": "hyperliquid", "counts": counts}
    if True:  # closest WAITs are always published; NOTHING_QUALIFIES only when no zones
        waits = []
        for v in verdicts:
            if v["label"] != "WAIT":
                continue
            fails = (v["_extra"] or {}).get("fails") or []
            if not fails:
                continue
            score = sum(f[3] for f in fails) + len(fails)
            waits.append((score, v["asset"], fails))
        waits.sort()
        cw = []
        for s, a, fails in waits[:3]:
            e = {"asset": a, "needs": [f[1] for f in fails],
                 "summary": {"price": f"{a}: needs {fails[0][1]}", "trend": f"{a}: waiting for {fails[0][1]}"}.get(fails[0][0], f"{a}: blocked by {fails[0][1]}"),
                 "distance_score": round(s, 3)}
            if fails[0][2] is not None:
                e["trigger_px"] = px(fails[0][2])
            cw.append(e)
        out["closest_waits"] = cw
    if counts.get("BUY_ZONE", 0) + counts.get("SHORT_ZONE", 0) == 0:
        out["status"] = "NOTHING_QUALIFIES"
    else:
        out["status"] = "QUALIFIES"
        out["zones"] = [{"asset": v["asset"], "label": v["label"], "reason": v["reason"]} for v in verdicts if v["label"] in ZONES]
    return out
