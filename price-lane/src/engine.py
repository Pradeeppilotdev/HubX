"""Readings per coin. Pure computation over the store; no API calls."""
import bisect, math
from store import HOUR, DAY, closed_bars

# ------------------------------------------------------------------ maths
def median(xs):
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def percentile(xs, p):
    s = sorted(xs)
    k = (len(s) - 1) * p / 100
    f = math.floor(k)
    return s[f] if f == len(s) - 1 else s[f] + (s[f + 1] - s[f]) * (k - f)


def theil_sen(ys):
    """slope = median pairwise slope; intercept = median(y - b*i); tau = Kendall tau-b (index has no ties)."""
    n = len(ys)
    slopes, s, ties = [], 0, 0
    for i in range(n):
        for j in range(i + 1, n):
            dy = ys[j] - ys[i]
            slopes.append(dy / (j - i))
            s += (dy > 0) - (dy < 0)
            ties += dy == 0
    b = median(slopes)
    a = median([ys[i] - b * i for i in range(n)])
    n0 = n * (n - 1) / 2
    tau = s / math.sqrt(n0 * (n0 - ties)) if n0 - ties > 0 else 0.0
    return b, a, tau


def wilder_atr(bars, period=14):
    """Wilder ATR; true range uses the prior close; seeded with an SMA of the first `period` TRs."""
    if len(bars) < period + 1:
        return None
    trs = [max(k["h"] - k["l"], abs(k["h"] - p["c"]), abs(k["l"] - p["c"])) for p, k in zip(bars, bars[1:])]
    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    return atr


def mean_sd(xs):
    m = sum(xs) / len(xs)
    return m, math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))


def usd_s(x):
    return f"${x / 1e6:.1f}M" if x >= 1e6 else f"${x / 1e3:.0f}k"


def apr(rate, interval_h=1):
    return rate * (24 / interval_h) * 365 * 100


# ------------------------------------------------------------------ helpers
def snapshots(c, coin, since, until):
    return c.execute("SELECT ts, oi, mark, premium FROM oi_snapshots WHERE coin=? AND ts>=? AND ts<=? ORDER BY ts",
                     (coin, since, until)).fetchall()


def at_or_before(snaps, ts_list, target, tol):
    """Latest snapshot with ts <= target and target - ts <= tol."""
    i = bisect.bisect_right(ts_list, target) - 1
    if i >= 0 and target - ts_list[i] <= tol:
        return snaps[i]
    return None


def wake_flags(b4, T):
    """Per closed 4h bar: notional volume >= mult x median of the same 4h slot over the prior 30 days."""
    out = []
    for i, b in enumerate(b4):
        slot = b["t"] % DAY
        prior = [x["v"] * x["c"] for x in b4[:i] if x["t"] % DAY == slot and b["t"] - x["t"] <= T["wake_lookback_days"] * DAY]
        if len(prior) < T["wake_min_slot_obs"]:
            out.append(None)
        else:
            out.append(b["v"] * b["c"] >= T["wake_mult"] * median(prior))
    return out


# ------------------------------------------------------------------ readings
def compute(c, coin, ctx, uni_meta, tier, rank, cross, book, st, now, CFG):
    T = CFG["thresholds"]
    maj = tier == "MAJOR"
    mark, oracle = float(ctx["markPx"]), float(ctx["oraclePx"])
    mid = float(ctx["midPx"]) if ctx.get("midPx") else mark
    premium = float(ctx["premium"]) if ctx.get("premium") is not None else None
    oi_base, rate = float(ctx["openInterest"]), float(ctx["funding"])
    R = {"market": {"mark": mark, "mid": mid, "oracle": oracle, "premium": premium, "oi_base": oi_base,
                    "oi_usd": round(oi_base * mark, 2), "funding_1h": rate, "day_ntl_vlm": float(ctx["dayNtlVlm"]),
                    "volume_rank": rank, "tier": tier, "max_leverage": uni_meta.get("maxLeverage")}}
    X = {"mark": mark, "mid": mid, "tier": tier, "maj": maj, "max_lev": uni_meta.get("maxLeverage") or 1}

    d1 = closed_bars(c, coin, "1d", now)
    b4 = closed_bars(c, coin, "4h", now, T["bars_4h"])
    b1 = closed_bars(c, coin, "1h", now, 60)
    R["_meta"] = {"closed_daily": len(d1), "closed_4h": len(b4), "source":
                  "hyperliquid: metaAndAssetCtxs, candleSnapshot 1d/4h/1h, fundingHistory, predictedFundings, l2Book"}
    X["n_daily"] = len(d1)

    # YTD (kept for leaderboards)
    from datetime import datetime, timezone
    y0 = int(datetime(datetime.fromtimestamp(now / 1000, timezone.utc).year, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
    yb = c.execute("SELECT t,o FROM bars WHERE coin=? AND iv='1d' AND t>=? AND t<=? ORDER BY t LIMIT 1", (coin, y0, now)).fetchone()
    X["ytd"] = mark / yb[1] - 1 if yb else None
    if yb:
        R["ytd"] = {"return": round(X["ytd"], 6), "base_open": yb[1], "since_listing": yb[0] > y0}

    if len(d1) < T["min_daily_candles"]:
        return R, X

    # ---- 3a trend (30 closed daily log closes) with hysteresis
    win = d1[-T["trend_days"]:]
    b, a, tau = theil_sen([math.log(k["c"]) for k in win])
    tl = math.exp(a + b * (len(win) - 1))
    enter = T["tau_enter_major"] if maj else T["tau_enter_alt"]
    stay = T["tau_stay_major"] if maj else T["tau_stay_alt"]
    prev = st.get("trend")
    if prev == "UP" and tau >= stay:
        trend = "UP"
    elif prev == "DOWN" and tau <= -stay:
        trend = "DOWN"
    elif b > 0 and tau >= enter:
        trend = "UP"
    elif b < 0 and tau <= -enter:
        trend = "DOWN"
    else:
        trend = "RANGE"
    st["trend"] = trend
    R["trend"] = {"state": trend, "slope_pct_day": round((math.exp(b) - 1) * 100, 4), "tau": round(tau, 4),
                  "previous": prev, "trend_line_now": tl, "days": len(win)}
    X.update(trend=trend, tau=tau, slope=math.exp(b) - 1, tl=tl, tau_enter=enter)
    X.setdefault("internal", {}).update(tau_enter=enter, tau_stay=stay)  # thresholds: internal log only

    # ---- 3b volatility
    atrd = wilder_atr(d1[-T["atr_seed_days"]:], T["atr_period"])
    atrd_pct = atrd / d1[-1]["c"]
    atr4 = wilder_atr(b4, T["atr_period"])
    R["volatility"] = {"atrd": atrd, "atrd_pct": round(atrd_pct, 6), "atr4h": atr4}
    sw = b4[-T["swing_bars_4h"]:] if b4 else []
    swing_lo4 = min(k["l"] for k in sw) if sw else None
    swing_hi4 = max(k["h"] for k in sw) if sw else None
    R["volatility"].update(swing_low_4h=swing_lo4, swing_high_4h=swing_hi4, swing_bars=len(sw))
    X.update(atrd=atrd, atrd_pct=atrd_pct, atr4=atr4, swing_lo4=swing_lo4, swing_hi4=swing_hi4)

    # ---- 3c position / pullback / bounce (20 closed daily)
    hi20, lo20 = max(k["h"] for k in d1[-20:]), min(k["l"] for k in d1[-20:])
    dist, pull, bounce = (mark - tl) / atrd, (hi20 - mark) / atrd, (mark - lo20) / atrd
    R["position"] = {"dist": round(dist, 4), "pullback": round(pull, 4), "bounce": round(bounce, 4),
                     "high_20d": hi20, "low_20d": lo20}
    X.update(dist=dist, pull=pull, bounce=bounce, hi20=hi20, lo20=lo20)

    # ---- 3d 4h timing (42 closed 4h log closes)
    if len(b4) >= T["timing_bars"]:
        s4, _, t4 = theil_sen([math.log(k["c"]) for k in b4[-T["timing_bars"]:]])
        ok_l, ok_s = t4 >= -T["timing_tau"], t4 <= T["timing_tau"]
        R["timing"] = {"status": "OK", "t4_slope_pct_bar": round((math.exp(s4) - 1) * 100, 4), "t4_tau": round(t4, 4),
                       "ok_long": ok_l, "ok_short": ok_s}
    else:
        t4, ok_l, ok_s = None, True, True
        R["timing"] = {"status": "WARMING_UP", "ok_long": True, "ok_short": True, "note": f"{len(b4)} closed 4h bars"}
    X.update(t4=t4, ok_long=ok_l, ok_short=ok_s)

    # ---- 4a funding
    hist = [r[0] for r in c.execute("SELECT rate FROM funding WHERE coin=? AND t>=? AND t<=?",
                                     (coin, now - CFG["funding_lookback_days"] * DAY, now))]
    f_apr = apr(rate)
    z = z_raw = m = sd = None
    if len(hist) >= T["funding_min_obs"]:
        m, sd = mean_sd(hist)
        z_raw = (rate - m) / sd if sd > 0 else 0.0
        z = (rate - m) / max(sd, T["funding_std_floor"])
    band_l = T["apr_long_major"] if maj else T["apr_long_alt"]
    band_s = T["apr_short_major"] if maj else T["apr_short_alt"]
    enter_l = (z is not None and z >= T["funding_z"]) or f_apr >= band_l
    enter_s = (z is not None and z <= -T["funding_z"]) or f_apr <= band_s
    if st.get("crowded_long"):
        crowded_l = not ((z is None or z < T["funding_z_exit"]) and f_apr < band_l)
    else:
        crowded_l = enter_l
    if st.get("crowded_short"):
        crowded_s = not ((z is None or z > -T["funding_z_exit"]) and f_apr > band_s)
    else:
        crowded_s = enter_s
    st["crowded_long"], st["crowded_short"] = crowded_l, crowded_s
    R["funding"] = {"status": "OK" if z is not None else "WARMING_UP", "rate_1h": rate, "apr_pct": round(f_apr, 2),
                    "z": round(z, 3) if z is not None else None, "z_raw_no_floor": round(z_raw, 3) if z_raw is not None else None,
                    "mean_30d": m, "sd_30d": sd, "n_obs": len(hist),
                    "crowded_long": crowded_l, "crowded_short": crowded_s}
    X.update(z=z, f_apr=f_apr, crowded_l=crowded_l, crowded_s=crowded_s)
    X.setdefault("internal", {}).update(funding_std_floor=T["funding_std_floor"], apr_band_long=band_l, apr_band_short=band_s)

    # cross-venue (predictedFundings)
    others = {}
    for venue, info in (cross or []):
        if venue != "HlPerp" and info and info.get("fundingRate") is not None:
            others[venue] = round(apr(float(info["fundingRate"]), info.get("fundingIntervalHours") or 8), 2)
    if others:
        med = median(list(others.values()))
        spread = f_apr - med
        tag = ("HL_LONG_PREMIUM" if spread >= T["cross_venue_pp"] else
               "HL_SHORT_PREMIUM" if spread <= -T["cross_venue_pp"] else "IN_LINE")
        R["cross_venue"] = {"status": "OK", "hl_apr_pct": round(f_apr, 2), "other_venues_apr_pct": others,
                            "median_other_apr_pct": round(med, 2), "spread_pp": round(spread, 2), "tag": tag}
    else:
        tag = "NO_CEX_REFERENCE"
        R["cross_venue"] = {"status": "NO_DATA", "tag": tag}
    X["cross_tag"] = tag

    # ---- 4b premium z vs own 15-min snapshots, last 7 d
    snaps = snapshots(c, coin, now - CFG["oi_keep_days"] * DAY, now)
    ts_list = [s[0] for s in snaps]
    prem = [s[3] for s in snaps if s[3] is not None and s[0] >= now - T["premium_window_days"] * DAY]
    prem_ts = [s[0] for s in snaps if s[3] is not None]
    if premium is not None and prem_ts and now - prem_ts[0] >= DAY and len(prem) >= T["premium_min_obs"]:
        pm, psd = mean_sd(prem)
        pz = (premium - pm) / max(psd, T["premium_std_floor"])
        pstate = "PREMIUM_HOT" if pz >= T["premium_z"] else "PREMIUM_COLD" if pz <= -T["premium_z"] else "NORMAL"
        R["premium"] = {"status": "OK", "now": premium, "z": round(pz, 3), "n_obs": len(prem), "state": pstate}
    else:
        pstate = "WARMING_UP"
        R["premium"] = {"status": "WARMING_UP", "now": premium, "state": pstate,
                        "history_h": round((now - prem_ts[0]) / HOUR, 2) if prem_ts else 0.0}
    X["premium_state"] = pstate

    # ---- 4c OI + price/OI matrix (base-unit OI; needs >= 24 h of snapshots)
    old = at_or_before(snaps, ts_list, now - DAY, T["snapshot_tolerance_min"] * 60_000)
    span_h = (now - ts_list[0]) / HOUR if ts_list else 0.0
    px_th = T["px_move_atr_frac"] * atrd_pct
    if old and old[1] > 0:
        d_oi, d_px = oi_base / old[1] - 1, mark / old[2] - 1
        d_oi_usd = (oi_base * mark) / (old[1] * old[2]) - 1
        if span_h >= T["oi_percentile_after_days"] * 24:
            moves = []
            for s in snaps[::4]:  # hourly samples
                o = at_or_before(snaps, ts_list, s[0] - DAY, T["snapshot_tolerance_min"] * 60_000)
                if o and o[1] > 0:
                    moves.append(abs(s[1] / o[1] - 1))
            oi_th, src = percentile(moves, T["oi_percentile"]), f"p{T['oi_percentile']} of own |d_oi_base_24h|"
        else:
            oi_th, src = (T["oi_move_major"] if maj else T["oi_move_alt"]), "fixed"
        p_up, p_dn = d_px >= px_th, d_px <= -px_th
        o_up, o_dn = d_oi >= oi_th, d_oi <= -oi_th
        mstate = ("NEW_LONGS" if p_up and o_up else "SHORT_COVERING" if p_up and o_dn else
                  "NEW_SHORTS" if p_dn and o_up else "LONGS_CLOSING" if p_dn and o_dn else "NEUTRAL")
        R["oi_matrix"] = {"status": "OK", "state": mstate, "d_oi_base_24h": round(d_oi, 5), "d_oi_usd_24h": round(d_oi_usd, 5),
                          "d_px_24h": round(d_px, 5), "history_h": round(span_h, 2)}
        X.setdefault("internal", {}).update(oi_threshold=round(oi_th, 5), oi_threshold_source=src, px_threshold=round(px_th, 5))
        X.update(oi_ok=True, d_px=d_px, d_oi=d_oi, o_up=o_up, p_dn=p_dn, px_flat=abs(d_px) < px_th, mstate=mstate)
    else:
        R["oi_matrix"] = {"status": "WARMING_UP", "state": "WARMING_UP", "history_h": round(span_h, 2),
                          "note": "needs a full day of this coin's own open-interest snapshots"}
        X.update(oi_ok=False, mstate="WARMING_UP", o_up=False, p_dn=False, px_flat=False)

    # ---- 4e blocks and downgrades
    long_block = X["crowded_l"] and X["oi_ok"] and X["p_dn"] and X["o_up"]
    short_block = X["crowded_s"] and X["oi_ok"] and X["px_flat"] and X["o_up"]
    dg_long, dg_short = [], []
    if crowded_l:
        dg_long.append(f"crowded longs (funding z {z:+.1f}, {f_apr:+.0f}% APR)" if z is not None else f"crowded longs ({f_apr:+.0f}% APR)")
    if pstate == "PREMIUM_HOT":
        dg_long.append(f"perp trading rich vs spot (premium z {R['premium']['z']:+.1f})")
    if tag == "HL_LONG_PREMIUM":
        dg_long.append(f"HL longs paying a premium vs CEX ({R['cross_venue']['spread_pp']:+.0f} pp APR)")
    if crowded_s:
        dg_short.append(f"crowded shorts (funding z {z:+.1f}, {f_apr:+.0f}% APR)" if z is not None else f"crowded shorts ({f_apr:+.0f}% APR)")
    if pstate == "PREMIUM_COLD":
        dg_short.append(f"perp trading cheap vs spot (premium z {R['premium']['z']:+.1f})")
    if tag == "HL_SHORT_PREMIUM":
        dg_short.append(f"HL shorts paying a premium vs CEX ({R['cross_venue']['spread_pp']:+.0f} pp APR)")

    # ---- 4d liquidations (forward-only Binance forceOrder feed; tags -> downgrade only, never block)
    beats = c.execute("SELECT COUNT(*) FROM liq_heartbeat WHERE minute>=? AND minute<=?",
                      ((now - DAY) // 60_000, now // 60_000)).fetchone()[0]
    cov = beats / 1440
    ll, ls = c.execute("SELECT COALESCE(SUM(CASE WHEN liq_side='long' THEN usd END),0), "
                       "COALESCE(SUM(CASE WHEN liq_side='short' THEN usd END),0) FROM liqs WHERE coin=? AND ts>=? AND ts<=?",
                       (coin, now - DAY, now)).fetchone()
    oi_usd = oi_base * mark
    liq_tag = None
    if cov >= T["liq_min_coverage"]:
        if ll >= T["liq_flush_oi_frac"] * oi_usd and ll >= T["liq_dominance"] * ls:
            liq_tag = "long flush in progress"
            dg_long.append(f"long flush in progress ({usd_s(ll)} longs liquidated 24h)")
        elif ls >= T["liq_flush_oi_frac"] * oi_usd and ls >= T["liq_dominance"] * ll:
            liq_tag = "short squeeze in progress"
            dg_short.append(f"short squeeze in progress ({usd_s(ls)} shorts liquidated 24h)")
    R["liquidations"] = {"status": "OK" if cov >= T["liq_min_coverage"] else "WARMING_UP", "venue": "binance",
                         "liq_long_usd_24h": round(ll, 2), "liq_short_usd_24h": round(ls, 2),
                         "coverage_24h": round(cov, 4), "tag": liq_tag,
                         "note": "Binance USD-M forceOrder stream (max 1 snapshot/symbol/s): totals are a lower bound"}

    # ---- 5 Petty Larceny readings (modifiers / reason text only)
    pl = {}
    wk = wake_flags(b4, T) if b4 else []
    wake_now = bool(wk and wk[-1])
    pl["wake"] = {"status": "OK" if wk and wk[-1] is not None else "WARMING_UP", "on": wake_now}
    if len(b4) >= 3:
        l3 = b4[-3:]
        hh_hl = l3[1]["h"] > l3[0]["h"] and l3[2]["h"] > l3[1]["h"] and l3[1]["l"] > l3[0]["l"] and l3[2]["l"] > l3[1]["l"]
        cont = hh_hl and any(w for w in wk[-3:])
    else:
        cont = False
    pl["continuation"] = {"on": cont}
    pl["extension"] = {"on": dist > T["extended_dist"], "dist": round(dist, 4)}
    exh, exh_status = False, "WARMING_UP"
    if len(b4) >= 13 and X["oi_ok"]:
        up12 = b4[-1]["c"] > b4[-13]["c"]
        vol_slope = theil_sen([k["v"] * k["c"] for k in b4[-6:]])[0]
        oi_pts = [at_or_before(snaps, ts_list, now - k * 4 * HOUR, T["snapshot_tolerance_min"] * 60_000) for k in range(6, -1, -1)]
        if all(oi_pts):
            oi_slope = theil_sen([p[1] for p in oi_pts])[0]
            exh, exh_status = up12 and vol_slope < 0 and oi_slope < 0, "OK"
    pl["exhaustion"] = {"status": exh_status, "on": exh}
    if exh:
        dg_long.append("rally losing fuel (price up 48h, 4h volume and OI falling)")
    fade = False
    if len(b1) >= 30:
        for i in range(len(b1) - T["fade_lookback_bars"], len(b1)):
            atr1 = wilder_atr(b1[:i], T["atr_period"])
            k = b1[i]
            rng = k["h"] - k["l"]
            if atr1 and i >= 13 and rng >= T["fade_range_atr"] * atr1 and k["c"] <= k["l"] + rng / 3 \
                    and b1[i - 1]["c"] - b1[i - 13]["c"] >= T["fade_runup_atr"] * atr1:
                fade = True
    pl["short_term_fade"] = {"on": fade, "bars": "1h"}
    R["petty_larceny"] = pl
    tags = []
    if wake_now:
        tags.append("volume waking")
    if cont:
        tags.append("momentum intact")
    if fade:
        tags.append("1h short-term fade")
    if liq_tag:
        tags.append(liq_tag)
    R["blocks"] = {"long_block": long_block, "short_block": short_block}
    R["downgrades"] = {"long": dg_long, "short": dg_short}
    X.update(long_block=long_block, short_block=short_block, dg_long=dg_long, dg_short=dg_short, tags=tags,
             wake=wake_now)

    # ---- book
    R["book"] = book
    X["book"] = book
    return R, X


def walk_book(levels, mid, side, pct):
    """Largest notional whose VWAP stays within pct of mid, walking one side. Returns (usd, truncated)."""
    lim = mid * (1 + pct) if side == "buy" else mid * (1 - pct)
    qty = notional = 0.0
    for lv in levels:
        p, s = float(lv["px"]), float(lv["sz"])
        if (side == "buy" and (notional + p * s) / (qty + s) <= lim) or (side == "sell" and (notional + p * s) / (qty + s) >= lim):
            qty += s
            notional += p * s
            continue
        # partial fill at this level: (N + q p) / (Q + q) = lim
        q = (lim * qty - notional) / (p - lim) if p != lim else 0.0
        if q > 0:
            notional += q * p
        return notional, False
    return notional, True


def book_reading(l2, maj):
    if not l2 or not l2.get("levels") or not l2["levels"][0] or not l2["levels"][1]:
        return {"status": "NO_DATA"}
    bids, asks = l2["levels"]
    mid = (float(bids[0]["px"]) + float(asks[0]["px"])) / 2
    out = {"status": "OK", "mid": mid, "levels": [len(bids), len(asks)]}
    for pct in ([0.01, 0.005] if maj else [0.01]):
        k = "1pct" if pct == 0.01 else "0p5pct"
        b, bt = walk_book(asks, mid, "buy", pct)
        s, stt = walk_book(bids, mid, "sell", pct)
        out[f"max_buy_usd_{k}"], out[f"buy_depth_truncated_{k}"] = round(b, 2), bt
        out[f"max_sell_usd_{k}"], out[f"sell_depth_truncated_{k}"] = round(s, 2), stt
    return out
