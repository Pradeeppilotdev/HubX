#!/usr/bin/env python3
"""HubX PRICE LANE: one full pass . One process, sequential per-coin loop.

Outputs (atomic writes):
  out/verdicts.json      same top-level shape as eth-trading (generated_at, chain, board, count, verdicts[])
  out/summary.json       market summary: counts, NOTHING_QUALIFIES + 3 closest WAITs
  out/leaderboards.json  YTD best/worst + strongest trend (polished in part 3)
Thresholds: config.local.json (gitignored).
"""
import json, logging, logging.handlers, os, sys, time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from store import Api, open_db, kv_get, kv_set, state_get, state_set, topup_bars, topup_funding, funding_last, \
    prune_bars, closed_bars, DAY, HOUR, MIN
import engine, decide, track, bnfeed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA, OUT, LOGS = (os.path.join(ROOT, d) for d in ("data", "out", "logs"))
for d in (DATA, OUT, LOGS):
    os.makedirs(d, exist_ok=True)

log = logging.getLogger("price-lane")
log.setLevel(logging.INFO)
logging.Formatter.converter = time.gmtime
_h = logging.handlers.RotatingFileHandler(os.path.join(LOGS, "price-lane.log"), maxBytes=5_000_000, backupCount=5)
_h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%SZ"))
log.addHandler(_h)
log.addHandler(logging.StreamHandler(sys.stdout))

CFG_PATH = os.path.join(ROOT, "config.local.json")
if not os.path.exists(CFG_PATH):
    sys.exit("missing config.local.json (thresholds are kept local, not in git)")
CFG = json.load(open(CFG_PATH))
T = CFG["thresholds"]
UNIVERSE_RULES = "v3"


def write_json(path, obj):
    """Atomic write; returns the exact bytes written (hashed for episodes.jsonl)."""
    data = json.dumps(obj, indent=1).encode()
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    return data


def is_stable(name, ctx):
    if name.upper() in CFG["stable_exclude"]:
        return True
    try:
        m, p = float(ctx["markPx"]), float(ctx["prevDayPx"])
        return abs(m - 1) <= 0.01 and abs(p - 1) <= 0.01
    except (TypeError, ValueError, KeyError):
        return False


def universe(c, meta, ctxs, cross, now):
    """Universe: top-N by dayNtlVlm, refreshed once a day at 00:05 UTC. Delisted, hyperp/pre-launch, stables excluded."""
    today = datetime.fromtimestamp(now / 1000, timezone.utc)
    live = {u["name"]: i for i, u in enumerate(meta["universe"]) if not u.get("isDelisted")}
    uni = kv_get(c, "universe")
    due = (not uni or uni.get("rules") != UNIVERSE_RULES or
           (uni["date"] != today.strftime("%Y-%m-%d") and today.hour * 60 + today.minute >= 5))
    if due:
        excluded = {}
        for n in live:
            if n in CFG["manual_exclude"]:
                excluded[n] = "manual exclude list"
            elif is_stable(n, ctxs[live[n]]):
                excluded[n] = "stablecoin / pegged"
            elif CFG["exclude_no_cex_reference"] and n not in CFG["force_include"] and \
                    not any(v != "HlPerp" and info and info.get("fundingRate") is not None for v, info in cross.get(n, [])):
                excluded[n] = "suspected hyperp / pre-launch (no external CEX perp reference)"
        ranked = sorted((n for n in live if n not in excluded), key=lambda n: float(ctxs[live[n]]["dayNtlVlm"] or 0), reverse=True)
        coins = ranked[:CFG["universe_size"]]
        prev = set(uni["coins"]) if uni else set()
        retired = sorted(prev - set(coins))
        top_ex = {n: r for n, r in excluded.items()
                  if float(ctxs[live[n]]["dayNtlVlm"] or 0) >= float(ctxs[live[coins[-1]]]["dayNtlVlm"] or 0)}
        uni = {"date": today.strftime("%Y-%m-%d"), "rules": UNIVERSE_RULES, "coins": coins,
               "retired": sorted(set((uni or {}).get("retired", [])) | set(retired)) if uni else [],
               "excluded_from_top": top_ex}
        kv_set(c, "universe", uni)
        log.info("universe refreshed: %d coins; excluded from top: %s; dropped out: %s", len(coins), top_ex, retired)
    return [n for n in uni["coins"] if n in live], live, uni


def tier_of(c, coin, now):
    if coin in CFG["major_coins"]:
        return "MAJOR"
    d = closed_bars(c, coin, "1d", now, 7)
    if len(d) >= 3:
        v = sorted(k["v"] * k["c"] for k in d)
        med = v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2
        if med >= T["major_median_ntl_usd"]:
            return "MAJOR"
    return "ALT"


def exit_review(n, label, reason, action, st, d, hour):
    """Derivatives layer: an open zone is re-checked at each closed 4h checkpoint (B1 for longs, S2 for shorts); if it fires the
    exit is flagged for review until the zone ends."""
    pub = st.get("published") or {}
    er = st.get("exit_review")
    if er and er.get("since") != pub.get("since"):
        st.pop("exit_review", None)
        er = None
    if label in decide.ZONES and d and hour is not None and hour % (4 * HOUR) == 0:
        rule = "B1" if label == "BUY_ZONE" else "S2"
        if d["rules"].get(rule) is True and not er:
            er = {"since": pub.get("since"), "rule": rule, "at": decide.iso(hour)}
            st["exit_review"] = er
    if er and label in decide.ZONES and action:
        action = dict(action, exit_review=f"{er['rule']} fired at the {er['at']} 4h checkpoint: review the exit")
        reason += f"; exit review: {er['rule']} fired at the 4h checkpoint"
    return reason, action


def main():
    t0 = time.time()
    api = Api(CFG["api_spacing_s"])
    c = open_db(os.path.join(DATA, "price_lane.sqlite"))
    track.init(c)
    jsonl = os.path.join(OUT, "episodes.jsonl")
    meta, ctxs = api.post({"type": "metaAndAssetCtxs"})
    cross = {name: venues for name, venues in api.post({"type": "predictedFundings"})}
    now = int(time.time() * 1000)
    coins, live, uni = universe(c, meta, ctxs, cross, now)

    # OI / mark / premium snapshot (one row per coin per refresh)
    c.executemany("INSERT OR REPLACE INTO oi_snapshots(ts, coin, oi, mark, premium) VALUES(?,?,?,?,?)",
                  [(now, n, float(ctxs[live[n]]["openInterest"]), float(ctxs[live[n]]["markPx"]),
                    float(ctxs[live[n]]["premium"]) if ctxs[live[n]].get("premium") is not None else None) for n in coins])
    c.execute("DELETE FROM oi_snapshots WHERE ts<?", (now - CFG["oi_keep_days"] * DAY,))
    c.commit()

    # derivatives layer: Binance/Deribit top-up + layer verdicts at the latest closed 1h bar (once per hour)
    dlayer, dl_hour = {}, None
    if T.get("deriv_layer", "off") != "off":
        try:
            dlayer, dl_hour = bnfeed.layer(c, coins, now, T, os.path.join(ROOT, "backtest", "data", "bn.sqlite"),
                                           os.path.join(ROOT, "backtest", "binance", "manifest.json"))
        except Exception:
            log.exception("derivatives layer: derivatives layer failed this pass; zones run without it (inert)")

    today0 = now - now % DAY
    y0 = int(datetime(datetime.fromtimestamp(now / 1000, timezone.utc).year, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
    after_0005 = now - today0 >= 5 * MIN
    verdicts, X_by, lb_rows = [], {}, []
    for rank, n in enumerate(coins, 1):
        ctx = ctxs[live[n]]
        # ---- data pulls: cached, topped up
        try:
            last_d = c.execute("SELECT MAX(t) FROM bars WHERE coin=? AND iv='1d'", (n,)).fetchone()[0]
            if last_d is None or (last_d < today0 and after_0005):
                topup_bars(api, c, n, "1d", now, min(y0, now - T["daily_backfill_days"] * DAY))
            topup_bars(api, c, n, "4h", now, now - CFG["bars_4h_keep"] * 4 * HOUR)
            topup_bars(api, c, n, "1h", now, now - CFG["bars_1h_keep"] * HOUR)
            fl = funding_last(c, n)
            if fl is None or now - fl >= HOUR:
                topup_funding(api, c, n, now, CFG["funding_lookback_days"])
            l2 = api.post({"type": "l2Book", "coin": n})
            c.commit()
        except Exception as e:
            log.warning("data pull failed for %s: %s", n, e)
            l2 = None
        # ---- readings + verdict
        st = state_get(c, n)
        try:
            tier = tier_of(c, n, now)
            book = engine.book_reading(l2, tier == "MAJOR")
            R, X = engine.compute(c, n, ctx, meta["universe"][live[n]], tier, rank, cross.get(n), book, st, now, CFG)
            if X["n_daily"] == 0:
                label, reason, action, hyst, extra = "WARMING_UP", "no usable price data yet", \
                    {"venue": "hyperliquid", "market": n, "instruction": "no new position",
                     "if_holding": "no reading yet: keep your own stop"}, {}, {}
            else:
                X["deriv"] = dlayer.get(n)
                label, reason, action, hyst, extra = decide.publish(n, X, st, now, T)
                reason, action = exit_review(n, label, reason, action, st, dlayer.get(n), dl_hour)
            R["hysteresis"] = hyst
            if T.get("deriv_layer", "off") != "off":
                d = dlayer.get(n)
                R["derivatives"] = {"status": "INERT" if not d or not d["known"] else "OK",
                                    "evaluated_bar_close": decide.iso(dl_hour) if dl_hour else None,
                                    "rules": d["rules"] if d else None, "atr1h": d["atr1h"] if d else None,
                                    "note": "UNKNOWN (null) = an input is missing; such a rule never fires"}
        except Exception as e:
            log.exception("assess failed for %s", n)
            R, X, extra, hyst = {}, {}, {}, {}
            label, reason, action = "NO_DATA", f"error computing readings ({e})", None
        # ---- episodes: one per published verdict change
        pubd = st.get("published")
        if pubd and st.get("episode_since") != pubd["since"]:
            first_ever = st.get("episode_since") is None and pubd["since"] < now
            pub_ms = now if first_ever else pubd["since"]
            note = (f"opened at track-record start; verdict published since {decide.iso(pubd['since'])}"
                    if first_ever else None)
            bk = (R or {}).get("book") or {}
            ref = bk["mid"] if bk.get("status") == "OK" else float(ctx.get("midPx") or ctx["markPx"])
            inputs = {"coin": n, "label": pubd["label"], "published_at": decide.iso(pub_ms),
                      "readings": {k: v for k, v in R.items() if k != "hysteresis"}, "action": action}
            eid = track.open_episode(c, n, pubd["label"], st.get("episode_label"), X.get("tier"), pub_ms, ref, X, action,
                                     inputs, note, jsonl, pubd.get("confirmed_by"), f"{n}: {pubd['reason']}",
                                     T["random_baseline_days"])
            st.update(episode_since=pubd["since"], episode_id=eid, episode_label=pubd["label"])
        state_set(c, n, st)
        c.commit()
        verdicts.append({"id": f"hl-price-{n}-{now // 1000}", "lane": "price", "asset": n, "chain": "hyperliquid",
                         "label": label, "reason": f"{n}: {reason}", "readings": R, "action": action,
                         "ts": decide.iso(now), "_extra": extra})
        X_by[n] = X
        lb_rows.append((n, label, X.get("ytd"), X.get("slope"), X.get("tau"), X.get("trend")))

    for (n,) in c.execute("SELECT DISTINCT coin FROM episodes e WHERE side != 0 AND NOT EXISTS "
                          "(SELECT 1 FROM scores s WHERE s.episode_id = e.id AND s.horizon = '7d')").fetchall():
        if n not in coins:
            try:
                topup_bars(api, c, n, "1h", now, now - CFG["bars_1h_keep"] * HOUR)
            except Exception as e:
                log.warning("1h top-up for scoring failed for %s: %s", n, e)
    scored = track.score_due(c, now)
    prune_bars(c, now, {"4h": CFG["bars_4h_keep"] + 10, "1h": CFG["bars_1h_keep"] + 24})
    c.commit()
    ts = decide.iso(now)
    summ = decide.summary(verdicts, X_by, T, ts)
    summ["universe"] = {"date": uni["date"], "size": len(coins), "excluded_from_top": uni.get("excluded_from_top", {}),
                        "retired": uni.get("retired", [])}
    # threshold numbers behind the public reasons: internal log only (logs/ is never synced or committed)
    with open(os.path.join(LOGS, "reason_detail.jsonl"), "w") as fh:
        for v in verdicts:
            Xv = X_by.get(v["asset"]) or {}
            fh.write(json.dumps({"ts": ts, "asset": v["asset"], "label": v["label"], "detail": Xv.get("detail", []),
                                 "thresholds": Xv.get("internal", {})}, default=str) + "\n")
    for v in verdicts:
        v.pop("_extra", None)
    vbytes = write_json(os.path.join(OUT, "verdicts.json"),
                        {"generated_at": ts, "chain": "hyperliquid", "board": None, "count": len(verdicts), "verdicts": verdicts})
    track.append_jsonl(jsonl, {"type": "refresh", "lane": "price", "chain": "hyperliquid", "generated_at": ts,
                               "count": len(verdicts), "counts": summ["counts"],
                               "verdicts_sha256": __import__("hashlib").sha256(vbytes).hexdigest()})
    write_json(os.path.join(OUT, "summary.json"), summ)
    write_json(os.path.join(OUT, "track_record.json"), track.track_record(c, ts))

    k = CFG["leaderboard_size"]
    rd = {v["asset"]: v["readings"] for v in verdicts}
    lab = {v["asset"]: v["label"] for v in verdicts}
    ent = lambda a, val, **kw: dict({"asset": a, "symbol": a, "label": lab[a], "value": round(val, 6)}, **kw)
    ytd = [(a, X_by[a]["ytd"]) for a in X_by if X_by[a].get("ytd") is not None]
    up = [(a, X_by[a]) for a in X_by if X_by[a].get("trend") == "UP"]
    dn = [(a, X_by[a]) for a in X_by if X_by[a].get("trend") == "DOWN"]
    fz = [(a, rd[a]["funding"]) for a in rd if rd[a].get("funding", {}).get("z") is not None]
    oi = [(a, rd[a]["oi_matrix"]) for a in rd if rd[a].get("oi_matrix", {}).get("status") == "OK"]
    boards = {
        "generated_at": ts,
        "best_this_year": {"by_ytd": [ent(a, v) for a, v in sorted(ytd, key=lambda r: -r[1])[:k]]},
        "worst_this_year": {"by_ytd": [ent(a, v) for a, v in sorted(ytd, key=lambda r: r[1])[:k]]},
        "strongest_uptrend": {"by_slope_pct_day": [ent(a, x["slope"] * 100, tau=round(x["tau"], 4))
                                                   for a, x in sorted(up, key=lambda r: -r[1]["slope"])[:k]]},
        "strongest_downtrend": {"by_slope_pct_day": [ent(a, x["slope"] * 100, tau=round(x["tau"], 4))
                                                     for a, x in sorted(dn, key=lambda r: r[1]["slope"])[:k]]},
        "most_crowded_longs": {"by_funding_z": [ent(a, f["z"], apr_pct=f["apr_pct"], crowded=f["crowded_long"])
                                                for a, f in sorted(fz, key=lambda r: -r[1]["z"])[:k] if f["z"] > 0]},
        "most_crowded_shorts": {"by_funding_z": [ent(a, f["z"], apr_pct=f["apr_pct"], crowded=f["crowded_short"])
                                                 for a, f in sorted(fz, key=lambda r: r[1]["z"])[:k] if f["z"] < 0]},
        "biggest_oi_build": ({"by_d_oi_base_24h": [ent(a, o["d_oi_base_24h"], d_oi_usd_24h=o["d_oi_usd_24h"], state=o["state"])
                                                   for a, o in sorted(oi, key=lambda r: -r[1]["d_oi_base_24h"])[:k]
                                                   if o["d_oi_base_24h"] > 0]}
                             if oi else {"status": "WARMING_UP", "note": "needs 24h of own OI snapshots"}),
        "notes": "ytd = mark / first daily open of the year (or listing) - 1; trends use the hysteresis trend state; "
                 "crowding by 30d funding z (std-floored)",
    }
    write_json(os.path.join(OUT, "leaderboards.json"), boards)
    log.info("pass done in %.1fs: %d coins, %d API calls, %d score rows added, %s, %s", time.time() - t0, len(coins),
             api.calls, scored, summ["counts"], summ["status"])


if __name__ == "__main__":
    main()
