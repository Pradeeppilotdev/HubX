"""SIGNALS (every 2 min, after tracking): readings -> derivatives rules -> one verdict per pot token + majors.
Writes out/verdicts.json and out/leaderboards.json, logs every label change to verdict_history, scores old calls."""
import json, logging, math, os, statistics, time
from datetime import datetime, timezone
from common import ROOT, kv_get, now_iso, record_error
import actions, readings, readpools, sizing, trackrecord, uniswap_api, v4

log = logging.getLogger("signals")
OUT = os.path.join(ROOT, "out")
MOMENTUM_KEYS = ["wake", "current_heat", "continuation", "short_term_fade", "extension", "exhaustion",
                 "pace_ignition", "buy_juice", "liquidity_deep_check"]
NO_DATA_MIN_UNRESOLVED = 5          # >= 5 of 9 readings UNRESOLVED -> NO_DATA
WAKE_TTL = 260 * 60


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------- Channel A state machine (WATCHING / PROMOTED / EXPIRED, TTL 260m) ----------------
def wake_state(conn, epoch_id, w, now):
    r = conn.execute("SELECT * FROM wake_state WHERE epoch_id=?", (epoch_id,)).fetchone()
    state, promoted = (r["state"], r["promoted_ts"]) if r else ("WATCHING", None)
    if state == "PROMOTED" and now - promoted > WAKE_TTL:
        state = "EXPIRED"
    if w["status"] == "OK" and w["positive"] and state != "PROMOTED":
        state, promoted = "PROMOTED", now
    conn.execute("INSERT OR REPLACE INTO wake_state VALUES(?,?,?,?,?,?,?,?)",
                 (epoch_id, state, promoted, w.get("H"), w.get("R"), now, "signals", now_iso()))
    return state, promoted


# ---------------- derivatives rules ----------------
def _nearest(rows, target, tol=600):
    best = min(rows, key=lambda r: abs(r[0] - target), default=None)
    return best if best and abs(best[0] - target) <= tol else None


def derivs_rules(conn, token, now):
    rows = conn.execute("SELECT poll_ts, coin, mark_px, open_interest, funding FROM perp_ctx WHERE token=? ORDER BY poll_ts",
                        (token,)).fetchall()
    if not rows:
        return None                                    # no perp: not a rejection, simply absent
    last = rows[-1]
    coin = last["coin"]
    if now - last["poll_ts"] > 900:
        return dict(status="UNRESOLVED", coin=coin, why="perp data is stale", _detail="latest poll older than 15 min")
    hist = [(r["poll_ts"], r["mark_px"], r["open_interest"]) for r in rows]
    out = dict(status="OK", coin=coin, mark=last["mark_px"], oi=last["open_interest"], funding_1h=last["funding"],
               source="hyperliquid:metaAndAssetCtxs (5-min polls), fundingHistory, candleSnapshot")
    candles = kv_get(conn, f"hl_candles_1h:{coin}") or []
    for name, secs in (("1h", 3600), ("24h", 86400)):
        ago = _nearest(hist, now - secs)
        p0 = ago[1] if ago else None
        psrc = "own poll"
        if p0 is None and candles:
            c = min(candles, key=lambda x: abs(x[0] / 1000 - (now - secs)))
            if abs(c[0] / 1000 - (now - secs)) <= 3600:
                p0, psrc = c[1], "1h candle close"
        oi0 = ago[2] if ago else None
        dp = (last["mark_px"] / p0 - 1) if p0 else None
        doi = (last["open_interest"] / oi0 - 1) if oi0 else None
        pdir = None if dp is None else ("UP" if dp >= 0.01 else "DOWN" if dp <= -0.01 else "FLAT")
        odir = None if doi is None else ("UP" if doi >= 0.02 else "DOWN" if doi <= -0.02 else "FLAT")
        if pdir is None or odir is None:
            state = "UNRESOLVED"
        elif "FLAT" in (pdir, odir):
            state = "FLAT"
        else:
            state = {("UP", "UP"): "NEW_LONGS", ("UP", "DOWN"): "SHORT_COVERING",
                     ("DOWN", "UP"): "NEW_SHORTS", ("DOWN", "DOWN"): "LONG_LIQUIDATION"}[(pdir, odir)]
        out[name] = dict(state=state, price_change=dp, oi_change=doi, price_dir=pdir, oi_dir=odir,
                         price_ref_source=psrc if p0 else None, oi_ref="own poll" if oi0 else "UNRESOLVED (no poll that old)")
    fh = [r[0] for r in conn.execute("SELECT funding FROM funding_hist WHERE coin=? AND time_ms >= ?",
                                     (coin, (now - 7 * 86400) * 1000))]
    if len(fh) >= 24 * 5:
        mu, sd = statistics.mean(fh), statistics.pstdev(fh)
        z = (last["funding"] - mu) / sd if sd > 0 else 0.0
        crowd = "CROWDED_LONG" if z >= 2 else "CROWDED_SHORT" if z <= -2 else "NEUTRAL"
        out["funding"] = dict(z=z, mean_7d=mu, sd_7d=sd, n=len(fh), state=crowd)
    else:
        out["funding"] = dict(state="UNRESOLVED", n=len(fh), why="not enough funding history yet", _detail="< 5 days of funding history")
    return out


# ---------------- verdict mapping ----------------
def pos(r, k):
    x = r.get(k) or {}
    return x.get("status") == "OK" and x.get("positive") is True


def neg(r, k):
    x = r.get(k) or {}
    return x.get("status") == "OK" and x.get("positive") is False


def verdict(token, sym, kind, r, dv, wake_st, trust, now):
    unres = [k for k in MOMENTUM_KEYS if (r.get(k) or {}).get("status") == "UNRESOLVED"]
    crowded = bool(dv and dv.get("funding", {}).get("state") == "CROWDED_LONG")
    d1h = (dv or {}).get("1h", {}).get("state")
    wake_on = wake_st == "PROMOTED"
    cont, exh, ext_, fade = pos(r, "continuation"), pos(r, "exhaustion"), pos(r, "extension"), pos(r, "short_term_fade")
    H = (r.get("wake") or {}).get("H")
    C = (r.get("continuation") or {}).get("value")
    # Returns (label, reason in words for outputs, detail with reading values and gates for internal logs/DB only)
    if trust:
        return "UNTRUSTED", trust, trust
    if len(unres) >= NO_DATA_MIN_UNRESOLVED:
        names = ", ".join(PLAIN.get(k, k) for k in unres[:3])
        return ("NO_DATA", f"not enough trading data to read this token ({names} unreadable)",
                f"{len(unres)} of 9 readings UNRESOLVED ({', '.join(unres[:3])}...)")
    if exh:
        return "COOLED", "the move looks exhausted", f"Exhaustion positive ({r['exhaustion']['value']:.2f} >= 0.40)"
    if d1h in ("LONG_LIQUIDATION", "NEW_SHORTS") and (dv["1h"]["price_change"] or 0) < 0:
        words = "longs being liquidated" if d1h == "LONG_LIQUIDATION" else "new shorts opening"
        return ("COOLED", f"perp market shows {words} while price falls",
                f"perp {d1h} over 1h with price {dv['1h']['price_change']:+.1%}")
    hot_core = (wake_on or cont) and neg(r, "exhaustion")
    if ext_:
        return ("HOT_STRETCHED", "price is stretched far above its recent base",
                f"Extension positive ({r['extension']['value']:.2f} >= 0.15, stretch {r['extension']['D']:.0%})")
    if hot_core and crowded:
        return ("HOT_STRETCHED", f"{'the token woke up' if wake_on else 'continuation is strong'} but perp longs are crowded",
                f"{'Wake' if wake_on else 'Continuation'} positive but funding CROWDED_LONG (z {dv['funding']['z']:+.1f})")
    if fade and cont and neg(r, "exhaustion"):
        return ("COOLING", "buying is fading while the trend still holds",
                f"Short-Term Fade positive ({r['short_term_fade']['value']:.2f}) while Continuation still holds ({C:.2f})")
    if hot_core:
        if wake_on:
            return "HOT", "the token woke up, with no sign of exhaustion", f"Wake promoted (H {H:.2f}), no Exhaustion"
        return "HOT", "continuation is strong, with no sign of exhaustion", f"Continuation positive ({C:.2f}), no Exhaustion"
    if (wake_on or cont) and not neg(r, "exhaustion"):
        return ("WAIT", "momentum is building, but exhaustion can't be read yet",
                "momentum positive but Exhaustion UNRESOLVED, so HOT is not called")
    return "WAIT", "no wake-up and no continuation: nothing to act on", "no Wake, no Continuation: nothing to act on"


PLAIN = {"wake": "wake-up", "current_heat": "heat", "continuation": "continuation", "short_term_fade": "fade",
         "extension": "stretch", "exhaustion": "exhaustion", "pace_ignition": "pace", "buy_juice": "buying pressure",
         "liquidity_deep_check": "liquidity depth"}


def _public(x):
    """Strip internal detail (_detail*) from anything written to out/."""
    if isinstance(x, dict):
        return {k: _public(v) for k, v in x.items() if not k.startswith("_detail")}
    if isinstance(x, list):
        return [_public(v) for v in x]
    return x


def _pool_label(protocol, pool):
    return f"{protocol} {pool[:6]}…{pool[-4:]}"


def pool_move(conn, ep, now):
    """Main-pool change in the last 24h. Returns (untrusted_reason, note).
    UNTRUSTED only when the new pool is shallower than the old one, or unverified (a v4 pool whose PoolId does not hash
    from its key, or with a hook). A move to a deeper verified pool (v2/v3/PancakeSwap via approved factory, or v4 with
    no hooks) keeps the normal verdict with a note; the new pool is followed from then on (it is the open epoch).
    If either pool's depth was never measured, deeper can't be shown, so it stays UNTRUSTED (never guessed)."""
    prev = conn.execute("""SELECT * FROM pool_epochs WHERE token=? AND epoch_id != ? AND start_ts < ?
                           ORDER BY start_ts DESC LIMIT 1""", (ep["token"], ep["epoch_id"], ep["start_ts"])).fetchone()
    if not prev or now - ep["start_ts"] >= 86400 or prev["pool"] == ep["pool"]:
        return None, None
    if ep["protocol"] == "v4":
        r = conn.execute("SELECT hooks, id_ok FROM v4_pools WHERE pool_id=?", (ep["pool"],)).fetchone()
        if not r or not r["id_ok"] or v4.is_hooked(r["hooks"]):
            return (f"main pool moved to an unverified or hooked pool "
                    f"({_pool_label(prev['protocol'], prev['pool'])} -> {_pool_label(ep['protocol'], ep['pool'])})"), None
    old = conn.execute("""SELECT liq_usd FROM price_obs WHERE epoch_id=? AND liq_usd IS NOT NULL
                          ORDER BY obs_ts DESC LIMIT 1""", (prev["epoch_id"],)).fetchone()
    new = conn.execute("""SELECT liq_usd FROM price_obs WHERE epoch_id=? AND liq_usd IS NOT NULL
                          ORDER BY obs_ts LIMIT 1""", (ep["epoch_id"],)).fetchone()
    move = f"{_pool_label(prev['protocol'], prev['pool'])} -> {_pool_label(ep['protocol'], ep['pool'])}"
    if not new:
        return f"main pool moved ({move}); depth of the new pool UNRESOLVED", None
    if not old:                       # old pool never measured: can't show deeper OR shallower -> note, not UNTRUSTED
        return None, f"pool moved, old depth unknown ({move}, new pool liquidity ${new[0]:,.0f})"
    if new[0] <= old[0]:
        return f"main pool moved to a shallower pool ({move}, liquidity ${old[0]:,.0f} -> ${new[0]:,.0f})", None
    return None, f"Main pool moved to a deeper pool ({move}, liquidity ${old[0]:,.0f} -> ${new[0]:,.0f})"


def trust_check(conn, ep, sec, L, now):
    """Trust = security (GoPlus) + pool authority + pool stability. Pool size is NOT a trust criterion (thin pools get a
    warning and a size limit instead). Returns (untrusted_reason | None, note | None). UNTRUSTED: v4 pool with an
    unknown custom hook, liquidity unreadable, > 25% of liquidity pulled in 24h (or a removal of unknown size), a pool
    change in the last 24h that was not a move to a deeper verified hook-free pool, or security not PASS."""
    if ep["protocol"] == "v4" and v4.is_hooked(ep.get("hooks")):
        return f"custom hook {ep['hooks']} (unknown hook logic; pool authority not established)", None
    if L is None:
        return "liquidity UNRESOLVED (no on-chain reserve reading)", None
    rows = conn.execute("SELECT kind, usd_value, block_ts FROM lp_events WHERE epoch_id=? AND block_ts >= ?",
                        (ep["epoch_id"], now - 86400)).fetchall()
    if any(r["kind"] == "burn" and r["usd_value"] is None for r in rows):
        return "liquidity removal of UNRESOLVED size in last 24h", None
    removed = sum(r["usd_value"] or 0 for r in rows if r["kind"] == "burn")
    added = sum(r["usd_value"] or 0 for r in rows if r["kind"] == "mint")
    pulled = max(0.0, removed - added)
    if pulled / (L + pulled) > 0.25:
        return f"{pulled / (L + pulled):.0%} of liquidity pulled in 24h", None
    bad, note = pool_move(conn, ep, now)
    if bad:
        return bad, None
    if sec is not None and sec["status"] == "FAIL":     # only an actual failing result is UNTRUSTED
        return "security FAIL: " + sec["fail_reasons"], note
    return None, note


def security_state(sec, kind):
    """'pass' | 'fail' | 'pending' (no record yet, call failed, or the result is incomplete) | 'major (benchmark)'."""
    if kind != "pot":
        return "major (benchmark)"
    if sec is None or sec["status"] == "UNRESOLVED":
        return "pending"
    return sec["status"].lower()


def market_cap(conn, token):
    r = conn.execute("""SELECT market_cap, observed_ts FROM gmgn_obs WHERE token=? AND market_cap > 0
                        ORDER BY observed_ts DESC LIMIT 1""", (token,)).fetchone()
    return (r["market_cap"], r["observed_ts"]) if r else (None, None)



# ---------------- track record ----------------
def score_history(conn, now):
    for h in conn.execute("SELECT * FROM verdict_history WHERE price_24h IS NULL AND call_ts <= ?", (now - 3600,)).fetchall():
        ep = conn.execute("SELECT epoch_id FROM pool_epochs WHERE token=? ORDER BY start_ts DESC LIMIT 1", (h["token"],)).fetchone()
        if not ep or not h["price_at_call"]:
            continue
        upd = {}
        for col, secs in (("1h", 3600), ("6h", 21600), ("24h", 86400)):
            if h[f"price_{col}"] is not None or now < h["call_ts"] + secs:
                continue
            o = conn.execute("""SELECT price_usd FROM price_obs WHERE epoch_id=? AND obs_ts BETWEEN ? AND ? AND price_usd IS NOT NULL
                                ORDER BY obs_ts LIMIT 1""", (ep[0], h["call_ts"] + secs, h["call_ts"] + secs + 900)).fetchone()
            if o:
                upd[f"price_{col}"] = o[0]
                upd[f"ret_{col}"] = o[0] / h["price_at_call"] - 1
        if upd:
            conn.execute("UPDATE verdict_history SET " + ", ".join(f"{k}=?" for k in upd) + " WHERE id=?",
                         list(upd.values()) + [h["id"]])


def hit_rates(conn):
    up, down = ("HOT", "HOT_STRETCHED"), ("COOLING", "COOLED")
    out = {}
    for lab in up + down:
        rows = conn.execute("SELECT ret_1h, ret_6h, ret_24h FROM verdict_history WHERE label=?", (lab,)).fetchall()
        d = {"calls": len(rows)}
        for i, hz in enumerate(("1h", "6h", "24h")):
            vals = [r[i] for r in rows if r[i] is not None]
            hits = sum(1 for v in vals if (v > 0 if lab in up else v < 0))
            d[hz] = {"scored": len(vals), "hit_rate": (hits / len(vals)) if vals else None}
        out[lab] = d
    return out


# ---------------- main ----------------
def _clean(x):
    if isinstance(x, float):
        if math.isnan(x) or math.isinf(x):
            return None
        return float(f"{x:.6g}") if x and abs(x) < 1 else round(x, 6)   # 6 significant figures for tiny prices
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_clean(v) for v in x]
    return x


def _write(path, obj):
    os.makedirs(OUT, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(_clean(_public(obj)), f, indent=1)
    os.replace(tmp, path)


def run(conn):
    now = int(time.time())
    ts = now_iso()
    rows = conn.execute("""SELECT p.token, p.symbol, p.kind, p.group_name, p.status, p.lane, e.*,
                                  COALESCE(v.fee, vp.fee_tier) AS fee, v.tick_spacing, v.hooks FROM pot p
                           JOIN pool_epochs e ON e.epoch_id = p.epoch_id
                           LEFT JOIN venue_pools vp ON vp.pool = e.pool
                           LEFT JOIN v4_pools v ON v.pool_id = e.pool
                           WHERE p.status IN ('active','untrusted') AND e.end_ts IS NULL""").fetchall()
    # thin pools: latest on-chain liquidity (last 15 min) under sizing.THIN_USD -> quote the 2% impact size
    latest_L = {r[0]: r[1] for r in conn.execute("""SELECT epoch_id, liq_usd FROM price_obs o WHERE obs_ts=(SELECT max(obs_ts)
                FROM price_obs WHERE epoch_id=o.epoch_id) AND obs_ts >= ?""", (now - 900,))}
    thin_eps = [dict(r) for r in rows if latest_L.get(r["epoch_id"]) is not None and latest_L[r["epoch_id"]] < sizing.THIN_USD]
    try:
        sizes = sizing.compute(conn, thin_eps)
    except Exception as e:
        record_error(conn, "signals", "sizing", e)
        sizes = {}
    secs = {r["token"]: dict(r) for r in conn.execute("SELECT * FROM security_cache")}
    perf = {r["token"]: dict(r) for r in conn.execute(
        "SELECT * FROM token_perf WHERE asof_date=(SELECT max(asof_date) FROM token_perf)")}
    verdicts, pending = [], []
    uniswap_api.new_cycle(conn)
    for row in rows:
        ep = dict(row)
        t, sym = ep["token"], ep["symbol"]
        pools_read = []
        try:
            M, M_ts = market_cap(conn, t)
            ready, pools_read = readpools.for_main(conn, ep, now)
            r = readings.compute(conn, ep, now, M, [p["pool"] for p in ready])
        except Exception as e:
            record_error(conn, "signals", "readings", f"{sym} {t}: {e!r}")
            r = {"_meta": {}}
            for k in MOMENTUM_KEYS:
                r[k] = readings.unresolved(f"reading error: {e!r}"[:120])
        L = r["_meta"].get("L")
        wst, wpromo = wake_state(conn, ep["epoch_id"], r["wake"], now) if r.get("wake") else ("WATCHING", None)
        dv = derivs_rules(conn, t, now)
        if ep["kind"] == "major":
            trust, epoch_note = trust_check(conn, ep, {"status": "PASS"}, L, now)
        else:
            trust, epoch_note = trust_check(conn, ep, secs.get(t), L, now)
        if ep["status"] == "untrusted":
            trust = trust or "removed from pot for diagnosis"
        label, reason, detail = verdict(t, sym, ep["kind"], r, dv, wst, trust, now)
        if epoch_note:
            reason = f"{reason}; {epoch_note}"
        sec_state = security_state(secs.get(t), ep["kind"])
        if sec_state == "pending":
            reason = f"{reason}; security check pending"
        Lt = latest_L.get(ep["epoch_id"])
        thin = None
        if Lt is not None and Lt < sizing.THIN_USD:
            s = sizes.get(ep["epoch_id"]) or {"status": "UNRESOLVED", "why": "quote not available this cycle"}
            thin = {"thin": True, "liquidity_usd": Lt, "max_buy_usd_2pct": s.get("max_buy_usd_2pct"),
                    "status": s.get("status"), "basis": s.get("basis") or s.get("why"), "ladder": s.get("ladder"),
                    "note": s.get("note"), "quoted_at": iso(s["ts"]) if s.get("ts") else None,
                    "warning": sizing.warning(Lt, s)}
            reason = f"{reason}; {thin['warning']}"
        price = next((o for o in [conn.execute("SELECT price_usd FROM price_obs WHERE epoch_id=? ORDER BY obs_ts DESC LIMIT 1",
                                               (ep["epoch_id"],)).fetchone()] if o), None)
        price = price[0] if price else None
        action, action_status = None, "pending"          # filled after the loop, in quote-priority order
        rd = dict(r)
        rd["wake"] = dict(rd.get("wake") or {}, state=wst, promoted_at=iso(wpromo) if wpromo else None)
        rd["derivatives"] = dv if dv else {"status": "NO_PERP"}
        rd["trust"] = {"untrusted_reason": trust, "security": sec_state,
                       "security_detail": ((secs.get(t) or {}).get("fail_reasons") or None) if ep["kind"] == "pot" else None,
                       "security_source": (secs.get(t) or {}).get("source") if ep["kind"] == "pot" else None,
                       "liquidity_usd": L,
                       "pool_authority": "uni_v4 PoolManager (PoolId verified from key)" if ep["protocol"] == "v4"
                       else f"{ep['protocol']} approved factory",
                       "custom_hook": ep.get("hooks") if v4.is_hooked(ep.get("hooks")) else None,
                       "pool_epoch_note": epoch_note}
        rd["thin_pool"] = thin or {"thin": False, "liquidity_usd": Lt}
        rd["pool"] = {"pool": ep["pool"], "venue": ep["protocol"], "quote": ep["quote_symbol"], "epoch_id": ep["epoch_id"]}
        rd["main_pool"] = dict(rd["pool"], liquidity_usd=L, used_for="liquidity, sizing, trust, action")
        rd["pools_read"] = pools_read
        rd["price_usd"] = price
        rd["market_cap"] = {"value": M, "source": "gmgn", "observed_at": iso(M_ts) if M_ts else None}
        rd["year"] = {k: (perf.get(t) or {}).get(k) for k in ("r7d", "r30d", "r90d", "r1y", "ytd")}
        rd["action_status"] = action_status
        rd["_detail_reason"] = detail
        rd["lane_kind"] = {"kind": ep["kind"], "lane": ep["lane"], "group": ep["group_name"]}
        v = {"id": f"eth-token-{t}-{now}", "lane": "token", "asset": t, "chain": "ethereum", "label": label,
             "reason": f"{sym}: {reason}", "readings": rd, "action": action, "ts": iso(now)}
        verdicts.append(v)
        pending.append((v, ep, label, reason, r, trust, price))
        conn.execute("INSERT OR REPLACE INTO readings VALUES(?,?,?,?,?,?)",
                     (t, now, ep["epoch_id"], json.dumps(_clean(rd))[:200000], "signals", ts))
        prev = conn.execute("SELECT label FROM verdict_history WHERE token=? ORDER BY id DESC LIMIT 1", (t,)).fetchone()
        if not prev or prev[0] != label:
            conn.execute("""INSERT INTO verdict_history(token,symbol,label,prev_label,call_ts,price_at_call,readings,reason,source,ts)
                            VALUES(?,?,?,?,?,?,?,?,?,?)""",
                         (t, sym, label, prev[0] if prev else None, now, price, json.dumps(_clean(rd))[:100000], detail,
                          "signals", ts))
            log.info("label %s %s -> %s: %s", sym, prev[0] if prev else None, label, detail)
    # Actions: quote order = label changed > HOT/HOT_STRETCHED/COOLING > WAIT, so the call budget goes to what matters
    for v, ep, label, reason, r, trust, price in sorted(pending, key=lambda x: uniswap_api.priority(conn, x[1]["token"], x[2], now)):
        sym = v["reason"].split(":")[0]
        try:
            action, action_status = actions.build(conn, ep, label, reason, r, trust, price, now)
        except Exception as e:
            record_error(conn, "signals", "action", f"{sym} {ep['token']}: {e!r}")
            action, action_status = None, f"action error: {e!r}"[:160]
        if action and action.get("thin_pool") and "thin pool:" not in reason:     # on-chain thin-pool text already says it
            v["reason"] = f"{v['reason']}; {action['thin_pool_warning']}"
        v["action"] = action
        v["readings"]["action_status"] = action_status
    log.info("uniswap quotes: %d calls this cycle (%s)", uniswap_api._State.calls, uniswap_api.cycle_summary())
    pot_tokens = [v for v in verdicts if v["readings"]["lane_kind"]["kind"] == "pot"]
    actionable = [v for v in pot_tokens if v["label"] in ("HOT", "COOLING")]
    board = None
    if not actionable:
        counts = {}
        for v in pot_tokens:
            counts[v["label"]] = counts.get(v["label"], 0) + 1
        board = {"label": "STAY_PUT", "reason": "nothing in the pot is HOT or COOLING; labels: " +
                 ", ".join(f"{k} {n}" for k, n in sorted(counts.items(), key=lambda x: -x[1]))}
    _write(os.path.join(OUT, "verdicts.json"), {"generated_at": iso(now), "chain": "ethereum", "board": board,
                                                "count": len(verdicts), "verdicts": verdicts})
    score_history(conn, now)

    def caution(v):
        dv = v["readings"]["derivatives"]
        return dv.get("status") == "OK" and (dv.get("funding", {}).get("state") == "CROWDED_LONG"
                                             or dv.get("1h", {}).get("state") in ("NEW_SHORTS", "LONG_LIQUIDATION"))
    hot = sorted([v for v in verdicts if v["label"] == "HOT"], key=lambda v: -((v["readings"]["wake"] or {}).get("H") or 0))
    worth = sorted([v for v in verdicts if v["label"] in ("HOT", "COOLING") and not caution(v)],
                   key=lambda v: -((v["readings"]["continuation"] or {}).get("value") or 0))
    yr = [v for v in verdicts if v["readings"]["year"].get("r1y") is not None]
    yt = [v for v in verdicts if v["readings"]["year"].get("ytd") is not None]
    ent = lambda v, k: {"asset": v["asset"], "symbol": v["reason"].split(":")[0], "label": v["label"], "value": k}
    lb = {"generated_at": iso(now),
          "hot_now": [ent(v, (v["readings"]["wake"] or {}).get("H")) for v in hot],
          "worth_buying": [ent(v, (v["readings"]["continuation"] or {}).get("value")) for v in worth],
          "best_this_year": {"by_1y": [ent(v, v["readings"]["year"]["r1y"]) for v in sorted(yr, key=lambda v: -v["readings"]["year"]["r1y"])[:25]],
                             "by_ytd": [ent(v, v["readings"]["year"]["ytd"]) for v in sorted(yt, key=lambda v: -v["readings"]["year"]["ytd"])[:25]]},
          "track_record": hit_rates(conn)}
    _write(os.path.join(OUT, "leaderboards.json"), lb)
    try:                                         # live track record (out/track_record.json), every 10 min
        trackrecord.run(conn, now)
    except Exception as e:
        record_error(conn, "signals", "trackrecord", repr(e)[:300])
        log.warning("track record failed: %r", e)
    log.info("signals: %d verdicts (%s)", len(verdicts),
             ", ".join(f"{k} {sum(1 for v in verdicts if v['label'] == k)}" for k in
                       ("HOT", "HOT_STRETCHED", "COOLING", "COOLED", "WAIT", "UNTRUSTED", "NO_DATA")))
