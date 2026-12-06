"""Decision table, hysteresis / confirmation / dwell, action blocks, market summary."""
import math
import re
from datetime import datetime, timezone
from store import HOUR, MIN
import derivs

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


# ------------------------------------------------------------------ trade plan + quality gate
def plan(side, X, T):
    """Entry zone, invalidation (trend line +/- k ATRd or last 4h swing +/- k' ATR4h, whichever is tighter),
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
    full = T.get("deriv_layer") == "full"
    atr1h = (X.get("deriv") or {}).get("atr1h") if full else None
    if atr1h and risk < T["deriv_stop_atr1h"] * atr1h:  # derivatives layer: stop never tighter than the 1h ATR floor
        inv = mid_e - T["deriv_stop_atr1h"] * atr1h if side == "long" else mid_e + T["deriv_stop_atr1h"] * atr1h
        risk = T["deriv_stop_atr1h"] * atr1h
    stop = risk / mid_e
    rr = reward / risk if risk > 0 else None          # gate: reward to t2
    rr_t1 = reward_t1 / risk if risk > 0 else None   # t1 stays the take-50% level; reported only
    t1_move = abs(t1 - mid_e) / mid_e
    target_ok = (not full) or t1_move >= T["deriv_min_target_pct"] / 100  # derivatives layer: minimum target move or no call
    ok = room and rr is not None and rr >= T["min_rr"] and stop <= T["max_stop_pct"] / 100 and target_ok
    # entry that would pass the gate. t2 = E +/- 3 ATRd, so R:R to t2 >= k  <=>  |E - inv| <= 3 ATRd / k;
    # stop <= m  <=>  E <= inv / (1 - m) (long) or E >= inv / (1 + m) (short)
    k, m = T["min_rr"], T["max_stop_pct"] / 100
    e_need = min(inv + 3.0 * a / k, inv / (1 - m)) if side == "long" else max(inv - 3.0 * a / k, inv / (1 + m))
    return dict(lo=lo, hi=hi, mid=mid_e, inv=inv, t1=t1, t2=t2, stop=stop, rr=rr, rr_t1=rr_t1, ok=ok, e_need=e_need, room=room,
                t1_move=t1_move, target_ok=target_ok, atr1h_floor=bool(atr1h and risk == T["deriv_stop_atr1h"] * atr1h))


def bounce_plan(ref, vlow_bn, px_bn, atr1h_bn, atrd, atr4, hi20, T):
    """Healthy-bounce long: entry at the 1h close, stop below the V low (V low - k x ATR4h, the
    swing buffer, never closer than the ATR(14,1h) floor), t1 = 20d high, t2 = entry + 3 ATRd; same gate as
    every zone plus the minimum target move. Binance-priced inputs are scaled to the trading venue's price."""
    sc = ref / px_bn if px_bn else 1.0
    inv = vlow_bn * sc - T["inv_swing_atr4"] * (atr4 or 0.0)
    a1 = (atr1h_bn or 0.0) * sc
    if a1 and ref - inv < T["deriv_stop_atr1h"] * a1:
        inv = ref - T["deriv_stop_atr1h"] * a1
    risk = ref - inv
    t1, t2 = hi20, ref + 3.0 * atrd
    stop = risk / ref
    rr = (t2 - ref) / risk if risk > 0 else None
    rr_t1 = (t1 - ref) / risk if risk > 0 else None
    t1_move = (t1 - ref) / ref
    ok = risk > 0 and rr >= T["min_rr"] and stop <= T["max_stop_pct"] / 100 and t1_move >= T["deriv_min_target_pct"] / 100
    return dict(lo=ref, hi=ref, mid=ref, inv=inv, t1=t1, t2=t2, stop=stop, rr=rr, rr_t1=rr_t1, ok=ok, room=risk > 0,
                t1_move=t1_move, target_ok=t1_move >= T["deriv_min_target_pct"] / 100, e_need=inv / (1 - T["max_stop_pct"] / 100))


def bounce_candidate(X, T):
    D = X.get("deriv")
    if not D or D["rules"].get("HB") is not True or D.get("vlow") is None or X.get("atrd") is None:
        return None
    P = bounce_plan(X["mark"], D["vlow"], D.get("px"), D.get("atr1h"), X["atrd"], X.get("atr4"), X["hi20"], T)
    txt = ("healthy bounce: a fresh multi-week low set in the last few days, price rising off it, "
           "OI falling (shorts closing), spot CVD rising")
    if not P["ok"]:
        return gate_wait("long", P, X, txt, T)
    X["bounce_plan"] = P
    return "BUY_ZONE", f"{txt}; stop below the V low", False, {"bounce": True}


def gate_wait(side, P, X, ctx_txt, T):
    """BUY_ZONE / SHORT_ZONE that fails the trade-quality gate -> WAIT."""
    rr_txt = f"{P['rr']:.2f}" if P["rr"] is not None else "n/a (stop beyond entry)"
    reason = f"{ctx_txt}: setup valid, risk too wide (stop {P['stop'] * 100:.1f}%, R:R to t2 {rr_txt})"
    if not P["room"]:
        reason += "; no room between the entry zone and the invalidation"
    if not P["target_ok"]:
        reason += f"; target t1 only {P['t1_move'] * 100:.1f}% away, too close to be worth the risk"
        _detail(X, f"min target move {T['deriv_min_target_pct']}%")
    verb = "buy at <=" if side == "long" else "sell at >="
    watch = f"a limit {verb} {px(P['e_need'])} (where reward-to-risk and stop size pass the gate; stop at {px(P['inv'])})"
    _detail(X, f"gate: R:R >= {T['min_rr']} to t2, stop <= {T['max_stop_pct']}%")
    gap = abs(X["mark"] - P["e_need"]) / X["atrd"]
    return "WAIT", reason, False, {"fails": [("price", watch, P["e_need"], gap)], "gate": True,
                                      "gate_stop_pct": round(P["stop"] * 100, 3),
                                      "gate_rr": round(P["rr"], 3) if P["rr"] is not None else None}


def rule_txt(r, T):
    s, l = "short window", "long window"
    return {"B1": f"price and spot CVD falling ({s})", "B2": f"price falling, OI rising, perp CVD falling ({l})",
            "B3": f"price falling, account long/short rising, volume falling ({l})",
            "S1": f"price rising, OI rising, account long/short falling ({l})", "S2": f"price and spot CVD rising ({s})",
            "S3": f"BTC price and DVOL rising ({s})"}[r]


def deriv_gate(side, X, T, ctx_txt):
    """Derivatives layer: blocks turn a zone into WAIT; otherwise stash the layer verdict for the action block."""
    mode = T.get("deriv_layer", "off")
    if mode == "off":
        return None
    blocked, conf, size, widen, unknown, note = derivs.apply(side, X.get("deriv"), mode)
    X["deriv_verdict"] = {"blocked": blocked, "confirmed": conf, "widen": widen, "unknown": unknown, "note": note,
                          "size": size if size is not None else T["deriv_size_plain"], "mode": mode,
                          "stop_mult": T["deriv_size_stop_mult"]}
    if blocked:
        txt = "; ".join(rule_txt(b, T) for b in blocked)
        return "WAIT", f"{ctx_txt}: setup valid, derivatives block {', '.join(blocked)} ({txt})", False, \
            {"fails": [("downgrade", f"derivatives block {', '.join(blocked)}: {txt}", None, 1.0)], "deriv_block": blocked}
    return None


def deriv_suffix(X):
    dv = X.get("deriv_verdict")
    if not dv or dv["mode"] != "full":
        return ""
    if dv["note"].startswith("derivatives layer inert"):
        return "; derivatives: inert (no Binance perp data)"
    return deriv_text(dv["note"], dv["size"], dv["widen"], dv["stop_mult"])


def deriv_text(note, size, widen, k):
    """The derivatives clause of a zone's reason; size is the pre-widening multiplier."""
    t = f"; derivatives: {note}"
    if size < 1 or widen:
        t += f", size x {size / (k if widen else 1):.2f}" + (" (stop widened)" if widen else "")
    return t


def sync_deriv_text(reason, action, T):
    """An issued zone plan stays fixed for 24h while the reason is rebuilt every pass: make the reason's derivatives
    clause describe the issued plan (its size_multiplier), so the text and the size field always agree."""
    i = reason.find("; derivatives: ")
    base = reason[:i] if i >= 0 else reason
    tail = ""
    if i >= 0:
        j = reason.find(" [held:", i)
        tail = reason[j:] if j >= 0 else ""
    d = (action or {}).get("derivatives")
    if not d:  # plan issued without a derivatives verdict: no clause, size field is the plan's
        return base + tail
    if d["note"].startswith("derivatives layer inert"):
        return base + "; derivatives: inert (no Binance perp data)" + tail
    k = T["deriv_size_stop_mult"]
    pre = d["size_multiplier"] * (k if d["stop_widened"] else 1)
    return base + deriv_text(d["note"], pre, d["stop_widened"], k) + tail


# ------------------------------------------------------------------ decision table (first match wins)
def _detail(X, text):
    """Threshold numbers behind a public reason: written to logs/reason_detail.jsonl, never published."""
    X.setdefault("detail", []).append(text)


def candidate(coin, X, pub, T):
    """Returns (label, reason, immediate, extra). `pub` = currently published label (for leave-buffers)."""
    X["deriv_verdict"] = None
    X["bounce_plan"] = None
    X["detail"] = []
    long_mode = T.get("long_mode", "trend")
    if long_mode == "bounce" and not (X.get("ctx_missing") or X["n_daily"] < T["min_daily_candles"]):
        b = bounce_candidate(X, T)
        if b:
            return b
    if X.get("ctx_missing") or X["n_daily"] < T["min_daily_candles"]:
        return "NO_DATA", f"not enough history yet ({X['n_daily']} closed daily candles)", True, {}
    tr, d, tl, a = X["trend"], X["dist"], X["tl"], X["atrd"]
    tags = X["tags"]
    tag_txt = ("; " + ", ".join(tags)) if tags else ""
    warm = [] if X["oi_ok"] else ["open-interest change not available yet (less than a day of OI history)"]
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
                return gate_wait("short", P, X, f"downtrend ({slope}), retesting the trend line ({d:+.2f} ATR)", T)
            dv = deriv_gate("short", X, T, f"downtrend ({slope}), retesting the trend line ({d:+.2f} ATR)")
            if dv:
                return dv
            return "SHORT_ZONE", (f"downtrend ({slope}), price retesting the trend line from below "
                                  f"({d:+.2f} ATR){tag_txt}{warm_txt}{deriv_suffix(X)}"), False, {}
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
            why = f"short needs a retest of the trend line (now {d:+.2f} ATR from it)"
            _detail(X, f"short zone {T['short_lo']}..{T['short_hi']} ATR")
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
            fails.append(("price", f"price {d:.2f} ATR above trend line, needs a pullback to <= {px(tl + b_hi * a)}",
                          tl + b_hi * a, d - b_hi))
        elif d < b_lo:
            fails.append(("price", f"price {abs(d):.2f} ATR below trend line, needs to reclaim >= {px(tl + b_lo * a)}",
                          tl + b_lo * a, b_lo - d))
        if X["pull"] < T["pullback_min"]:
            fails.append(("price", f"only {X['pull']:.2f} ATR off the 20d high, needs a pullback to <= {px(X['hi20'] - T['pullback_min'] * a)}",
                          X["hi20"] - T["pullback_min"] * a, T["pullback_min"] - X["pull"]))
        if not X["ok_long"]:
            fails.append(("timing", f"falling knife on 4h (t4 tau {X['t4']:+.2f}, still falling too steeply)", None, 1.0))
            _detail(X, f"4h timing needs t4 tau >= {-T['timing_tau']}")
        _detail(X, f"buy zone {b_lo}..{b_hi} ATR, pullback >= {T['pullback_min']} ATR")
        for g in X["dg_long"]:
            fails.append(("downgrade", g, None, 1.0))
        if not fails:
            P = plan("long", X, T)
            if not P["ok"]:
                return gate_wait("long", P, X, f"uptrend ({slope}), pulled back {X['pull']:.1f} ATR ({d:+.2f} ATR)", T)
            dv = deriv_gate("long", X, T, f"uptrend ({slope}), pulled back {X['pull']:.1f} ATR ({d:+.2f} ATR)")
            if dv:
                return dv
            if long_mode != "trend":
                why = "only healthy-bounce longs are published" if long_mode == "bounce" else "longs paused"
                return "WAIT", (f"uptrend ({slope}), pulled back {X['pull']:.1f} ATR ({d:+.2f} ATR): trend-pullback longs are "
                                f"off ({why}; backtest: negative edge after costs){tag_txt}"), False, \
                    {"fails": [("downgrade", f"trend-pullback longs off ({why})", None, 1.0)]}
            # 7. BUY_ZONE (+ when volume waking: reason text only)
            plus = " (BUY_ZONE+)" if X["wake"] else ""
            return "BUY_ZONE", (f"uptrend ({slope}), pulled back {X['pull']:.1f} ATR to the trend line "
                                f"({d:+.2f} ATR){plus}{tag_txt}{warm_txt}{deriv_suffix(X)}"), False, {}
        # 8. WAIT
        return "WAIT", f"uptrend ({slope}), but {fails[0][1]}{tag_txt}{warm_txt}", False, {"fails": fails}

    # 9. RANGE
    need = X["tau_enter"] - abs(X["tau"])
    _detail(X, f"trend needs |tau| >= {X['tau_enter']}")
    return "WAIT", f"no clear trend ({slope}): the 30-day trend is not strong enough yet{tag_txt}", False, \
        {"fails": [("trend", f"a stronger 30-day trend (now |tau| {abs(X['tau']):.2f})", None, 10 + need * 10)]}


# ------------------------------------------------------------------ action blocks
def zone_action(coin, side, X, now, T):
    book, maj = X["book"], X["maj"]
    P = X["bounce_plan"] if side == "long" and X.get("bounce_plan") else plan(side, X, T)
    lo, hi, inv, t1, t2, stop = P["lo"], P["hi"], P["inv"], P["t1"], P["t2"], P["stop"]
    dv = X.get("deriv_verdict")
    size_mult, rr2, rr1 = 1.0, P["rr"], P["rr_t1"]
    if dv:
        size_mult = dv["size"]
        if dv["widen"]:  # size-only reading: stop distance x k, size cut so the $ risk is unchanged
            k = T["deriv_size_stop_mult"]
            inv = P["mid"] - k * (P["mid"] - inv) if side == "long" else P["mid"] + k * (inv - P["mid"])
            stop, size_mult = stop * k, size_mult / k
            rr2, rr1 = rr2 / k, rr1 / k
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
           "stop_distance_pct": round(stop * 100, 3), "reward_to_t1_over_risk": round(rr1, 3),
           "reward_to_t2_over_risk": round(rr2, 3), "size_multiplier": round(size_mult, 4),
           "max_size_usd_1pct": round(size, 2), "depth_truncated": bool(book.get(trunc_k, False)),
           "leverage_cap": cap, "suggested_leverage": min(cap, 3),
           "risk_note": f"<= 2% of account at risk if invalidation hits: size = 0.02*account / {stop:.4f}",
           "steps": steps, "issued_at": iso(now), "valid_until": iso(now + 24 * HOUR), "tags": []}
    if side == "long" and X.get("bounce_plan"):
        act["setup"] = "healthy_bounce"
        act["steps"][0] = "buy at the 1h close (entry_zone = that price)"
    if dv:
        act["derivatives"] = {"verdict": "confirmed" if dv["confirmed"] else "plain", "confirmed_by": dv["confirmed"],
                              "note": dv["note"], "inputs_unknown": dv["unknown"], "stop_widened": dv["widen"],
                              "size_multiplier": round(size_mult, 4), "exit_review": "re-check " +
                              ("B1" if side == "long" else "S2") + " at each closed 4h checkpoint"}
        if size_mult < 1:
            act["risk_note"] += f"; derivatives: size x {size_mult:.2f}"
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
        a["if_holding"] = f"longs: take partial; trail stop to {px(m - 1.5 * at)}"
    elif label == "EXTENDED_DOWN":
        a["if_holding"] = f"shorts: take partial; trail stop to {px(m + 1.5 * at)}"
    elif extra.get("why") == "long_block":
        a["if_holding"] = f"longs: cut or tighten stop to {px(m - 1.0 * at)}: flush risk"
    else:
        sp = plan("short", X, T)["inv"]
        a["if_holding"] = (f"longs: against the trend, stop at {px(X['lo20'] - 0.25 * at)} (just under the 20-day low); "
                           f"shorts: stop at {px(sp)} (the short invalidation)")
    return a


# ------------------------------------------------------------------ hysteresis + publish
_LEGACY = [  # wording stored by older versions in a still-published verdict -> current public wording
    (re.compile(r" \(([-+]?[0-9.]+) ATR, zone [-+0-9.]+\.\.[-+0-9.]+\)"), r" (now \1 ATR from it)"),
    (re.compile(r"positioning data warming up"), "open-interest change not available yet (less than a day of OI history)"),
    (re.compile(r", needs \|tau\| >= [0-9.]+\)"), "): the 30-day trend is not strong enough yet"),
    (re.compile(r", needs >= -?[0-9.]+\)"), ", still falling too steeply)"),
    (re.compile(r" \(dist [<>]= -?[0-9.]+\)"), ""),
    (re.compile(r" \(R:R >= [0-9.]+ to t2, stop <= [0-9.]+% at "), " (where reward-to-risk and stop size pass the gate; stop at "),
    (re.compile(r" \(needs >= [0-9.]+%\)"), ", too close to be worth the risk"),
    (re.compile(r" \(mark [-+] [0-9.]+ ATRd\)"), ""),
    (re.compile(r"\(20d low - [0-9.]+ ATRd\)"), "(just under the 20-day low)"),
    (re.compile(r"\(section 8 short invalidation\)"), "(the short invalidation)"),
    (re.compile(r"stop widened [0-9.]+x"), "stop widened"),
    (re.compile(r" closed daily candles, need [0-9]+\)"), " closed daily candles)"),
]


def legacy_clean(text, T):
    if not isinstance(text, str):
        return text
    for rx, rep in _LEGACY:
        text = rx.sub(rep, text)
    s, l = str(T.get("deriv_l_short")), str(T.get("deriv_l_long"))
    return re.sub(r"\((\d+)h\)", lambda m: "(short window)" if m.group(1) == s else "(long window)" if m.group(1) == l
                  else m.group(0), text)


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
    p["reason"] = legacy_clean(p["reason"], T)
    if p.get("action"):
        p["action"] = {k: legacy_clean(v, T) if isinstance(v, str) else v for k, v in p["action"].items()}
    if p["label"] in ZONES and "valid_until_ms" not in p["action"]:
        p["action"]["valid_until_ms"] = p["since"] + 24 * HOUR
    if p["label"] in ZONES:  # plans issued before the derivatives layer existed were full size
        p["action"].setdefault("size_multiplier", 1.0)
    shown_reason = p["reason"]
    if p["label"] in ZONES:
        shown_reason = sync_deriv_text(shown_reason, p["action"], T)
    if st.get("pending"):
        pen = st["pending"]
        held = "dwell" if now - p["since"] < T["min_dwell_min"] * MIN and pen["count"] >= T["confirm_refreshes"] else "confirmation"
        shown_reason += f" [held: {pen['label']} pending, waiting on {held}]"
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
