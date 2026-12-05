"""TRACK RECORD: live scoring of the ETH lane's calls.
Primary: signal-exit trades for HOT (and HOT_STRETCHED as "don't buy"), see "signal-exit trades" below.
Secondary: fixed 1h/6h/24h windows for every published verdict change (episode), described next.

One row per verdict_history entry (track_record table, same id). Reference price = the main pool's on-chain mid at the
call (verdict_history.price_at_call, which signals takes from price_obs). Each episode is scored at 1h, 6h and 24h
from the swaps we store for that main pool:
  - return      = last trade price in the window / reference - 1 (the pool's mid at the window end when no trade)
  - max gain    = best trade price in the window / reference - 1 (excursion from the call, may be negative)
  - max drawdown= worst trade price in the window / reference - 1
Dust trades (under MIN_TRADE_USD) are ignored. Trade prices are fee-adjusted to approximate the mid (a buy pays mid/(1-fee), a sell gets mid*(1-fee)).
A window is left unscored (with a reason) when the main pool changed during it, a swap gap is open on it, or there is
neither a trade nor a mid observation to end it on. Nothing is guessed.

Stances follow the action: HOT = "buy" (right if the return is positive); HOT_STRETCHED ("don't chase") / COOLED /
UNTRUSTED = "don't buy" (right if the
price fell). Other labels are scored for returns only.
Baselines, same window: the average return of all other pot tokens (same scoring), and doing nothing (return 0).
Edges are stance-signed: buy = return - baseline; don't buy = baseline - return (what staying out saved).
Writes out/track_record.json. The output has no thresholds: counts, rates and returns only."""
import bisect, json, logging, math, os, statistics, time
from datetime import datetime, timezone
from common import ROOT, kv_get, kv_set, now_iso

log = logging.getLogger("trackrecord")
OUT = os.path.join(ROOT, "out")
HORIZONS = (("1h", 3600), ("6h", 21600), ("24h", 86400))
BUY, DONT = ("HOT",), ("HOT_STRETCHED", "COOLED", "UNTRUSTED")
LABELS = ("HOT", "HOT_STRETCHED", "COOLING", "COOLED", "UNTRUSTED", "WAIT", "NO_DATA")
END_SLACK = 900          # a mid observation within 15 min after the window end can close a window with no trades
REF_SLACK = 900          # baseline tokens: mid observation within 15 min before the call
EVERY = 600              # live run interval (s)
MIN_TRADE_USD = 10       # dust trades are ignored: their price is token-unit rounding noise (seen: $3e-15 "buys" at 270x mid)

DDL = """CREATE TABLE IF NOT EXISTS track_record (
  id INTEGER PRIMARY KEY, token TEXT NOT NULL, symbol TEXT, label TEXT NOT NULL, prev_label TEXT, stance TEXT,
  call_ts INTEGER NOT NULL, epoch_id TEXT, ref_price REAL, ref_source TEXT,
  ret_1h REAL, gain_1h REAL, dd_1h REAL, base_1h REAL, nbase_1h INTEGER, why_1h TEXT,
  ret_6h REAL, gain_6h REAL, dd_6h REAL, base_6h REAL, nbase_6h INTEGER, why_6h TEXT,
  ret_24h REAL, gain_24h REAL, dd_24h REAL, base_24h REAL, nbase_24h INTEGER, why_24h TEXT,
  final INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL, ts TEXT NOT NULL)"""


def stance(label):
    return "buy" if label in BUY else "dont_buy" if label in DONT else None


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fee(protocol, fee_tier):
    if protocol == "v2":
        return 0.003
    if fee_tier is None or fee_tier >= 0x800000:     # unknown / v4 dynamic-fee flag: no adjustment
        return 0.0
    return fee_tier / 1e6


class Data:
    """All main-pool epochs, their fee-adjusted trade prices and mid observations, in memory (a few 100k rows)."""

    def __init__(self, conn):
        self.epochs = {}                      # token -> [(start, end, epoch_id)]
        fee = {}
        for r in conn.execute("""SELECT e.epoch_id, e.token, e.pool, e.protocol, e.start_ts, e.end_ts, v.fee_tier
                                 FROM pool_epochs e LEFT JOIN venue_pools v ON v.pool = e.pool"""):
            self.epochs.setdefault(r[1], []).append((r[4], r[5], r[0]))
            fee[r[0]] = (r[2], _fee(r[3], r[6]))
        self.trades = {}                      # epoch_id -> (ts list, price list)
        for eid, ts, side, px in conn.execute(
                """SELECT s.epoch_id, s.block_ts, s.side, s.exec_price_usd FROM swaps s JOIN pool_epochs e
                   ON e.epoch_id = s.epoch_id AND e.pool = s.pool
                   WHERE s.exec_price_usd > 0 AND s.block_ts IS NOT NULL AND s.usd_value >= ? ORDER BY s.block_ts, s.log_index""", (MIN_TRADE_USD,)):
            f = fee[eid][1]
            mid = px * (1 - f) if side == "buy" else px / (1 - f)
            t = self.trades.setdefault(eid, ([], []))
            t[0].append(ts)
            t[1].append(mid)
        self.obs = {}                         # epoch_id -> (ts list, mid list)
        for eid, ts, px in conn.execute("SELECT epoch_id, obs_ts, price_usd FROM price_obs WHERE price_usd > 0 ORDER BY obs_ts"):
            o = self.obs.setdefault(eid, ([], []))
            o[0].append(ts)
            o[1].append(px)
        self.open_gaps = {r[0].split(":", 1)[1] for r in conn.execute(
            "SELECT stream FROM gaps WHERE resolved_ts IS NULL AND stream LIKE 'swap:%'")}
        self.pot = {r[0] for r in conn.execute("SELECT token FROM pot WHERE kind='pot'")}

    def epoch_at(self, token, t):
        for s, e, eid in self.epochs.get(token, ()):
            if s <= t and (e is None or e > t):
                return eid, e
        return None, None

    def mid_before(self, eid, t, slack=REF_SLACK):
        ts, px = self.obs.get(eid, ((), ()))
        i = bisect.bisect_right(ts, t) - 1
        return px[i] if i >= 0 and t - ts[i] <= slack else None

    def mid_after(self, eid, t, slack=END_SLACK):
        ts, px = self.obs.get(eid, ((), ()))
        i = bisect.bisect_left(ts, t)
        return px[i] if i < len(ts) and ts[i] - t <= slack else None

    def window(self, eid, end_ts, t0, secs, ref, now):
        """(ret, gain, dd, why) for the window (t0, t0+secs] on epoch eid. why is set when unscored."""
        t1 = t0 + secs
        if now < t1:
            return None, None, None, "window still open"
        if end_ts is not None and end_ts < t1:
            return None, None, None, "main pool changed during the window"
        if eid in self.open_gaps:
            return None, None, None, "open swap gap on the main pool"
        ts, px = self.trades.get(eid, ((), ()))
        a, b = bisect.bisect_right(ts, t0), bisect.bisect_right(ts, t1)
        path = px[a:b]
        end = path[-1] if path else self.mid_after(eid, t1)
        if end is None:
            if now < t1 + END_SLACK:
                return None, None, None, "window still open"
            return None, None, None, "no trade and no mid observation to end the window on"
        path = path or [end]
        return end / ref - 1, max(path) / ref - 1, min(path) / ref - 1, None


def _baseline(d, token, t0, secs, now, cache):
    key = (t0, secs)
    if key not in cache:
        rets = {}
        for tok in d.pot:
            eid, end_ts = d.epoch_at(tok, t0)
            ref = d.mid_before(eid, t0) if eid else None
            if not ref:
                continue
            r = d.window(eid, end_ts, t0, secs, ref, now)[0]
            if r is not None:
                rets[tok] = r
        cache[key] = rets
    others = [r for tok, r in cache[key].items() if tok != token]
    return (sum(others) / len(others), len(others)) if others else (None, 0)


def score(conn, now=None, d=None):
    now = now or int(time.time())
    conn.execute(DDL)
    for lab in LABELS:                         # stances follow the current action mapping, also on finished rows
        conn.execute("UPDATE track_record SET stance=? WHERE label=?", (stance(lab), lab))
    have = {r[0] for r in conn.execute("SELECT id FROM track_record WHERE final=1")}
    rows = [h for h in conn.execute("SELECT id, token, symbol, label, prev_label, call_ts, price_at_call FROM verdict_history")
            if h[0] not in have]
    if not rows:
        return 0
    d = d or Data(conn)
    cache = {}
    for hid, tok, sym, lab, prev, t0, pac in rows:
        eid, end_ts = d.epoch_at(tok, t0)
        ref, src = (pac, "main-pool mid at the call") if pac else (d.mid_before(eid, t0) if eid else None, "main-pool mid observation")
        vals = {}
        final = now >= t0 + 86400 + END_SLACK
        for hz, secs in HORIZONS:
            if not eid or not ref:
                r = (None, None, None, "no main pool or reference price at the call")
            else:
                r = d.window(eid, end_ts, t0, secs, ref, now)
            b, nb = _baseline(d, tok, t0, secs, now, cache) if r[0] is not None else (None, 0)
            vals.update({f"ret_{hz}": r[0], f"gain_{hz}": r[1], f"dd_{hz}": r[2], f"base_{hz}": b, f"nbase_{hz}": nb,
                         f"why_{hz}": r[3]})
            if r[3] == "window still open":
                final = False
        cols = ["id", "token", "symbol", "label", "prev_label", "stance", "call_ts", "epoch_id", "ref_price", "ref_source",
                *vals.keys(), "final", "source", "ts"]
        conn.execute(f"INSERT OR REPLACE INTO track_record({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                     [hid, tok, sym, lab, prev, stance(lab), t0, eid, ref, src if ref else None, *vals.values(),
                      int(final), "trackrecord", now_iso()])
    conn.commit()
    return len(rows)


# ---------------- signal-exit trades (primary) ----------------
# A HOT trade is held from the call until the FIRST exit signal HubX already publishes or computes:
#   the label becomes COOLING, COOLED, UNTRUSTED or NO_DATA (WAIT, HOT_STRETCHED and repeat HOT calls keep the trade);
#   Exhaustion or Short-Term Fade turns positive; Buy Juice dries up (its reading goes to "no recent
#   trading" after having been measurable during the hold); liquidity drops (the trust check reports liquidity pulled, or
#   the pool turns thin); or the token leaves the pot (it stops being read for two cycles in a row).
# A reading signal that fires in the same cycle as the label change is reported as the label change.
# HOT_STRETCHED episodes are tracked the same way and scored as "don't buy" (right if the price fell while it lasted).
TRADE_LABELS = ("HOT", "HOT_STRETCHED")
EXIT_LABELS = {"HOT": ("COOLING", "COOLED", "UNTRUSTED", "NO_DATA")}   # a HOT trade holds through WAIT / HOT_STRETCHED / HOT
                                                                        # HOT_STRETCHED: any label change ends the call
BJ_STALE = ("not enough recent trading to measure buying pressure", "fewer than two non-stale blocks")
TDDL = """CREATE TABLE IF NOT EXISTS signal_trades (
  id INTEGER PRIMARY KEY, token TEXT NOT NULL, symbol TEXT, label TEXT NOT NULL, stance TEXT, entry_ts INTEGER NOT NULL,
  entry_price REAL, exit_ts INTEGER, exit_price REAL, exit_reason TEXT, status TEXT NOT NULL, ret REAL, hold_s INTEGER,
  max_gain REAL, max_dd REAL, base_ret REAL, nbase INTEGER, source TEXT NOT NULL, ts TEXT NOT NULL)"""


def _exit_flag(p, state):
    """Reading-based exit signal in one cycle's readings payload (None if none). state carries Buy Juice / thin history."""
    bj = p.get("buy_juice") or {}
    dried = bool(state.get("bj_seen")) and bj.get("status") != "OK" and bj.get("why") in BJ_STALE
    if bj.get("status") == "OK":
        state["bj_seen"] = True
    thin = (p.get("thin_pool") or {}).get("thin")
    turned_thin = thin is True and state.get("thin") is False
    if thin is not None:
        state["thin"] = thin
    ur = (p.get("trust") or {}).get("untrusted_reason") or ""
    if (p.get("exhaustion") or {}).get("positive") is True:
        return "exhaustion turned positive"
    if (p.get("short_term_fade") or {}).get("positive") is True:
        return "short-term fade turned positive"
    if dried:
        return "buying dried up"
    if "liquidity" in ur and "pulled" in ur:
        return "liquidity pulled"
    if turned_thin:
        return "pool turned thin"
    return None


def _token_path(d, token, t0, t1):
    """Fee-adjusted trade prices of the token's main pools in (t0, t1]."""
    out = []
    for s_, e_, eid in d.epochs.get(token, ()):
        if s_ > t1 or (e_ is not None and e_ <= t0):
            continue
        ts, px = d.trades.get(eid, ((), ()))
        out += px[bisect.bisect_right(ts, t0):bisect.bisect_right(ts, t1)]
    return out


def _mid_last(d, token, t):
    for s_, e_, eid in d.epochs.get(token, ()):
        if s_ <= t:
            m = d.mid_before(eid, t, slack=10 ** 9)
            if m:
                return m
    return None


def _pot_avg(d, token, t0, t1):
    rets = []
    for tok in d.pot:
        if tok == token:
            continue
        eid, end_ts = d.epoch_at(tok, t0)
        if not eid or (end_ts is not None and end_ts < t1):
            continue
        a, b = d.mid_before(eid, t0), d.mid_before(eid, t1)
        if a and b:
            rets.append(b / a - 1)
    return (sum(rets) / len(rets), len(rets)) if rets else (None, 0)


def trades(conn, d, now):
    conn.execute(TDDL)
    cycles = [r[0] for r in conn.execute("SELECT DISTINCT calc_ts FROM readings ORDER BY calc_ts")]
    hist = {}
    for r in conn.execute("SELECT id, token, symbol, label, call_ts, price_at_call FROM verdict_history ORDER BY id"):
        hist.setdefault(r[1], []).append(r)
    n = 0
    conn.execute("DELETE FROM signal_trades")
    for tok, hs in hist.items():
        held_until = None
        for i, (hid, _, sym, lab, t0, entry) in enumerate(hs):
            if lab not in TRADE_LABELS:
                continue
            if lab == "HOT" and held_until is not None and t0 < held_until:
                continue                                  # a repeat HOT call while the trade is still held
            ends = EXIT_LABELS.get(lab)
            nxt = next((h for h in hs[i + 1:] if (h[3] in ends if ends else h[3] != lab)), None)
            t1 = nxt[4] if nxt else None
            end = t1 if t1 is not None else now
            pay = {c: json.loads(pl) for c, pl in conn.execute(
                "SELECT calc_ts, payload FROM readings WHERE token=? AND calc_ts>=? AND calc_ts<=? ORDER BY calc_ts",
                (tok, t0, end))}
            state = {}
            if t0 in pay:
                _exit_flag(pay[t0], state)            # entry cycle: only records Buy Juice / thin state
            exit_ts = exit_px = reason = None
            missing, first_missing = 0, None
            for c in cycles[bisect.bisect_right(cycles, t0):bisect.bisect_right(cycles, end)]:
                p = pay.get(c)
                if p is None:
                    missing += 1
                    first_missing = first_missing or c
                    if missing >= 2:
                        exit_ts, reason = first_missing, "left the pot"
                        exit_px = _mid_last(d, tok, first_missing)
                        break
                    continue
                missing, first_missing = 0, None
                if t1 is not None and c == t1:
                    exit_ts, reason, exit_px = c, f"label became {nxt[3]}", nxt[5] or p.get("price_usd")
                    break
                f = _exit_flag(p, state)
                if f:
                    exit_ts, reason, exit_px = c, f, p.get("price_usd")
                    break
            if exit_ts is None and t1 is not None:      # label changed on a cycle we have no readings for
                exit_ts, reason, exit_px = t1, f"label became {nxt[3]}", nxt[5]
            if lab == "HOT":
                held_until = exit_ts if exit_ts is not None else float("inf")
            st = stance(lab)
            row = dict(id=hid, token=tok, symbol=sym, label=lab, stance=st, entry_ts=t0, entry_price=entry,
                       exit_ts=exit_ts, exit_price=exit_px, exit_reason=reason, status="open", ret=None, hold_s=None,
                       max_gain=None, max_dd=None, base_ret=None, nbase=0)
            if exit_ts is not None:
                if entry and exit_px:
                    path = _token_path(d, tok, t0, exit_ts) + [exit_px]
                    b, nb = _pot_avg(d, tok, t0, exit_ts)
                    row.update(status="closed", ret=exit_px / entry - 1, hold_s=exit_ts - t0,
                               max_gain=max(path) / entry - 1, max_dd=min(path) / entry - 1, base_ret=b, nbase=nb)
                else:
                    row.update(status="unscored: no mid price at entry or exit", hold_s=exit_ts - t0)
            cols = list(row) + ["source", "ts"]
            conn.execute(f"INSERT INTO signal_trades({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                         list(row.values()) + ["trackrecord", now_iso()])
            n += 1
    conn.commit()
    return n


def trade_stats(conn):
    out = {}
    rows = conn.execute("SELECT * FROM signal_trades").fetchall()
    for lab in TRADE_LABELS:
        rs = [r for r in rows if r["label"] == lab]
        cl = [r for r in rs if r["status"] == "closed"]
        sgn = 1 if stance(lab) == "buy" else -1
        d = {"stance": "buy" if sgn == 1 else "don't buy", "calls": sum(1 for h in conn.execute(
                 "SELECT 1 FROM verdict_history WHERE label=?", (lab,))), "trades": len(rs), "closed_trades": len(cl),
             "open_trades": sum(1 for r in rs if r["status"] == "open"),
             "unscored": sum(1 for r in rs if r["status"].startswith("unscored"))}
        d.update(_tstats(cl, sgn))
        reasons = {}
        for r in cl:
            reasons.setdefault(r["exit_reason"], []).append(r)
        d["by_exit_reason"] = {k: {"trades": len(v), **{kk: vv for kk, vv in _tstats(v, sgn).items()
                                                         if kk in ("win_rate_pct", "mean_return_pct", "median_return_pct",
                                                                   "median_hold_min", "edge_vs_pot_average_mean_pct")}}
                               for k, v in sorted(reasons.items(), key=lambda x: -len(x[1]))}
        out[lab] = d
    return out


def _tstats(cl, sgn):
    ret = [r["ret"] for r in cl]
    wb = [r for r in cl if r["base_ret"] is not None]
    hold = [r["hold_s"] / 60 for r in cl]
    return {"win_rate_pct": _pct(sum(1 for x in ret if sgn * x > 0) / len(ret) if ret else None),
            "mean_return_pct": _pct(_m(ret)), "median_return_pct": _pct(statistics.median(ret) if ret else None),
            "median_hold_min": round(statistics.median(hold), 1) if hold else None,
            "mean_hold_min": round(_m(hold), 1) if hold else None,
            "mean_max_gain_pct": _pct(_m([r["max_gain"] for r in cl])),
            "mean_max_drawdown_pct": _pct(_m([r["max_dd"] for r in cl])),
            "pot_average_mean_return_pct": _pct(_m([r["base_ret"] for r in wb])),
            "edge_vs_pot_average_mean_pct": _pct(_m([sgn * (r["ret"] - r["base_ret"]) for r in wb])),
            "beat_pot_average_rate_pct": _pct(sum(1 for r in wb if sgn * (r["ret"] - r["base_ret"]) > 0) / len(wb) if wb else None),
            "edge_vs_do_nothing_mean_pct": _pct(_m([sgn * x for x in ret]))}


def _m(xs):
    return sum(xs) / len(xs) if xs else None


def stats(conn):
    out = {}
    rows = conn.execute("SELECT * FROM track_record").fetchall()
    for lab in LABELS:
        rs = [r for r in rows if r["label"] == lab]
        st = stance(lab)
        d = {"stance": {"buy": "buy", "dont_buy": "don't buy"}.get(st, "none (returns only)"), "episodes": len(rs)}
        for hz, _ in HORIZONS:
            sc = [r for r in rs if r[f"ret_{hz}"] is not None]
            ret = [r[f"ret_{hz}"] for r in sc]
            wb = [r for r in sc if r[f"base_{hz}"] is not None]
            h = {"scored": len(sc),
                 "mean_return_pct": _pct(_m(ret)), "median_return_pct": _pct(statistics.median(ret) if ret else None),
                 "mean_max_gain_pct": _pct(_m([r[f"gain_{hz}"] for r in sc])),
                 "mean_max_drawdown_pct": _pct(_m([r[f"dd_{hz}"] for r in sc])),
                 "pot_average_mean_return_pct": _pct(_m([r[f"base_{hz}"] for r in wb]))}
            if st:
                sgn = 1 if st == "buy" else -1
                h["hit_rate_pct"] = _pct(sum(1 for x in ret if sgn * x > 0) / len(ret) if ret else None)
                h["edge_vs_pot_average_mean_pct"] = _pct(_m([sgn * (r[f"ret_{hz}"] - r[f"base_{hz}"]) for r in wb]))
                h["beat_pot_average_rate_pct"] = _pct(
                    sum(1 for r in wb if sgn * (r[f"ret_{hz}"] - r[f"base_{hz}"]) > 0) / len(wb) if wb else None)
                h["edge_vs_do_nothing_mean_pct"] = _pct(_m([sgn * x for x in ret]))
            why = {}
            for r in rs:
                if r[f"ret_{hz}"] is None and r[f"why_{hz}"]:
                    why[r[f"why_{hz}"]] = why.get(r[f"why_{hz}"], 0) + 1
            h["unscored"] = why
            d[hz] = h
        out[lab] = d
    span = conn.execute("SELECT min(call_ts), max(call_ts) FROM track_record").fetchone()
    return out, span


def _pct(x):
    return None if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))) else round(x * 100, 3)


def write(conn, now=None):
    now = now or int(time.time())
    by_label, span = stats(conn)
    sig = trade_stats(conn)
    obj = {"generated_at": iso(now), "chain": "ethereum", "lane": "eth-trading",
           "episodes_from": iso(span[0]) if span[0] else None, "episodes_to": iso(span[1]) if span[1] else None,
           "signal_exits": sig,
           "signal_exits_method": {
               "entry": "the main pool's mid when the token turns HOT (or HOT_STRETCHED)",
               "exit": "the mid at the first of: the label becomes COOLING, COOLED, UNTRUSTED or NO_DATA (WAIT, "
                       "HOT_STRETCHED and repeat HOT calls keep the trade); Exhaustion or Short-Term Fade turns positive; "
                       "Buy Juice dries up (no recent trading after having been measurable during the hold); liquidity "
                       "drops (liquidity pulled, or the pool turns thin); or the token leaves the pot. A reading signal in "
                       "the same cycle as a label change counts as the label change",
               "per_trade": "return, hold time, max gain and max drawdown while held (fee-adjusted main-pool trades), exit reason",
               "stances": "HOT is 'buy' (a win if the price rose by the exit); HOT_STRETCHED is 'don't buy' (a win if it "
                          "fell), tracked from its call until its label changes or a reading exit signal fires",
               "baselines": "the average mid-to-mid return of all other pot tokens over the same hold, and doing nothing",
               "open": "trades still held are counted as open and left out of the stats"},
           "fixed_windows_method": {
               "episode": "every published verdict change, including a token's first verdict",
               "reference_price": "the main pool's on-chain mid price at the call",
               "scoring": "1h, 6h and 24h windows from our stored swaps on the main pool (trade prices adjusted for the pool fee)",
               "return": "last trade price in the window vs the reference (the pool's mid at the window end if no trade)",
               "max_gain": "best trade price in the window vs the reference",
               "max_drawdown": "worst trade price in the window vs the reference",
               "stances": "HOT is 'buy' (right if the price rose); HOT_STRETCHED (don't chase), COOLED and UNTRUSTED "
                          "are 'don't buy' (right if the price fell); other labels show returns only",
               "baselines": "the same-window average return of all other pot tokens, and doing nothing (return 0)",
               "edges": "stance-signed: for 'buy' return minus baseline, for 'don't buy' baseline minus return",
               "unscored": "windows still open, or where the main pool changed, a swap gap is open, or nothing ends the "
                           "window; never guessed"},
           "fixed_windows": by_label}
    kv_set(conn, "trackrecord_stats", {"generated_at": obj["generated_at"], "by_label": by_label, "signal_exits": sig},
           "trackrecord")
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "track_record.json")
    with open(path + ".tmp", "w") as f:
        json.dump(obj, f, indent=1)
    os.replace(path + ".tmp", path)
    return obj


def summary(conn, label, horizons=("1h", "6h")):
    """Short track-record figures for one label (for the action), from the last run. None until a run exists."""
    st = kv_get(conn, "trackrecord_stats")
    d = (st or {}).get("by_label", {}).get(label)
    if not d:
        return None
    keys = ("scored", "hit_rate_pct", "mean_return_pct", "median_return_pct", "edge_vs_pot_average_mean_pct")
    sx = (st.get("signal_exits") or {}).get(label) or {}
    skeys = ("closed_trades", "win_rate_pct", "mean_return_pct", "median_return_pct", "median_hold_min",
             "edge_vs_pot_average_mean_pct")
    return {"as_of": st["generated_at"], "stance": d["stance"],
            "signal_exits": {k: sx.get(k) for k in skeys} if sx else None,
            "fixed_windows": {hz: {k: d[hz].get(k) for k in keys} for hz in horizons}}


def typical_hold_min(conn, label="HOT"):
    st = kv_get(conn, "trackrecord_stats") or {}
    return ((st.get("signal_exits") or {}).get(label) or {}).get("median_hold_min")


def run(conn, now=None, force=False):
    """Live hook (called by signals every cycle; does the work every EVERY seconds)."""
    now = now or int(time.time())
    last = kv_get(conn, "trackrecord_last", 0) or 0
    if not force and now - last < EVERY:
        return
    t = time.time()
    d = Data(conn)
    n = score(conn, now, d)
    nt = trades(conn, d, now)
    write(conn, now)
    kv_set(conn, "trackrecord_last", now, "trackrecord")
    log.info("track record: %d episodes (re)scored, %d signal trades rebuilt in %.1fs", n, nt, time.time() - t)


if __name__ == "__main__":
    from common import db
    c = db()
    run(c, force=True)
    c.commit()
    print(json.dumps(json.load(open(os.path.join(OUT, "track_record.json")))["signal_exits"], indent=1))
