"""Derivatives layer (SPEC section 12): CVD, long/short ratios, OI, funding, DVOL trend states on closed 1h bars,
and the BUY_ZONE / SHORT_ZONE blocks, confirms and size-only readings built from them.

Shared by the live lane (src/run.py) and the backtest replay; both read the same tables:
  bn_k1h / bn_s1h (coin, ts=bar open, o, h, l, c, v, tbv, qv, tbq)   perp / spot 1h klines (quote volumes for CVD)
  bn_h1m (coin, ts=bar close, oi, ls_g, ls_tp)                      metrics as known at the bar close
  bn_funding (coin, ts, rate, interval_h)                           Binance settlements
  bn_dvol (coin, ts=bar open, o, h, l, c)                           Deribit DVOL 1h
All thresholds come from config.local.json ("deriv_*"). Missing input = UNKNOWN: a rule needing one never fires.
"""
import bisect, math
from collections import deque

HOUR = 3_600_000
DAY = 24 * HOUR
KEYS = ("px", "vol", "oi", "acct", "top", "pcvd", "scvd", "dvol")
_PAIRS = {}


def windows(T):
    """(short, long) bar counts from config."""
    return int(T["deriv_l_short"]), int(T["deriv_l_long"])
RULES = ("B1", "B2", "B3", "C1", "C2", "S1", "S2", "S3", "D1", "D2", "D3", "SZ", "HB")


def ts_slope(ys, L):
    if L not in _PAIRS:
        _PAIRS[L] = [(i, j, j - i) for i in range(L) for j in range(i + 1, L)]
    s = sorted((ys[j] - ys[i]) / d for i, j, d in _PAIRS[L])
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _log(x):
    return math.log(x) if x is not None and x > 0 else None


class Hourly:
    """Aligned hourly arrays for one coin on a contiguous grid of bar-close times t0..t1 (missing = None)."""

    def __init__(self, c, coin, t0, t1, T):
        self.coin, self.t0 = coin, t0
        n = (t1 - t0) // HOUR + 1
        self.ts = [t0 + k * HOUR for k in range(n)]
        z = lambda: [None] * n
        self.px, self.h, self.l, self.qv, self.tbq = z(), z(), z(), z(), z()
        self.sqv, self.stbq, self.oi, self.acct, self.top, self.dvol = z(), z(), z(), z(), z(), z()
        q = lambda sql, a: c.execute(sql, a).fetchall()
        for ts, h, l, cl, qv, tbq in q("SELECT ts, h, l, c, qv, tbq FROM bn_k1h WHERE coin=? AND ts>=? AND ts<=?",
                                       (coin, t0 - HOUR, t1 - HOUR)):
            k = (ts + HOUR - t0) // HOUR
            self.px[k], self.h[k], self.l[k], self.qv[k], self.tbq[k] = cl, h, l, qv, tbq
        for ts, qv, tbq in q("SELECT ts, qv, tbq FROM bn_s1h WHERE coin=? AND ts>=? AND ts<=?", (coin, t0 - HOUR, t1 - HOUR)):
            k = (ts + HOUR - t0) // HOUR
            self.sqv[k], self.stbq[k] = qv, tbq
        for ts, oi, g, tp in q("SELECT ts, oi, ls_g, ls_tp FROM bn_h1m WHERE coin=? AND ts>=? AND ts<=?", (coin, t0, t1)):
            k = (ts - t0) // HOUR
            self.oi[k], self.acct[k], self.top[k] = oi, g, tp
        for ts, cl in q("SELECT ts, c FROM bn_dvol WHERE coin=? AND ts>=? AND ts<=?", (coin, t0 - HOUR, t1 - HOUR)):
            self.dvol[(ts + HOUR - t0) // HOUR] = cl
        self.funding = q("SELECT ts, rate FROM bn_funding WHERE coin=? AND ts>=? AND ts<=? ORDER BY ts",
                         (coin, t0 - 100 * DAY, t1))
        self.has_perp = any(x is not None for x in self.px)


class Rolling:
    """Mean/std of the prior `win` values (None skipped), O(1) per step."""

    def __init__(self, win):
        self.q, self.win, self.s, self.ss, self.n = deque(), win, 0.0, 0.0, 0

    def std(self, min_n):
        if self.n < max(min_n, 2):
            return None
        var = (self.ss - self.s * self.s / self.n) / (self.n - 1)
        return math.sqrt(var) if var > 0 else None

    def push(self, x):
        self.q.append(x)
        if x is not None:
            self.s, self.ss, self.n = self.s + x, self.ss + x * x, self.n + 1
        if len(self.q) > self.win:
            y = self.q.popleft()
            if y is not None:
                self.s, self.ss, self.n = self.s - y, self.ss - y * y, self.n - 1


class Pct:
    """Rank of a value against the prior `win` values (sorted window)."""

    def __init__(self, win):
        self.q, self.srt, self.win = deque(), [], win

    def rank(self, x, min_n):
        if x is None or len(self.srt) < min_n:
            return None
        return bisect.bisect_left(self.srt, x) / len(self.srt)

    def push(self, x):
        self.q.append(x)
        if x is not None:
            bisect.insort(self.srt, x)
        if len(self.q) > self.win:
            y = self.q.popleft()
            if y is not None:
                del self.srt[bisect.bisect_left(self.srt, y)]


def _and(*xs):
    if any(x is False for x in xs):
        return False
    return True if all(x is True for x in xs) else None


def _or(*xs):
    if any(x is True for x in xs):
        return True
    return False if all(x is False for x in xs) else None


def run(H, T, want, cache=None):
    """Walk the grid in order; return {ts: result} for bar-close times in `want` (a set).
    cache: optional {ts: [16 slopes]} (live lane): slopes found there are reused, computed ones are added to it.
    result = {"known": bool, "rules": {rule: True/False/None}, "states": {...}, "atr1h": float|None, ...}."""
    zt, win, min_n = T["deriv_z"], T["deriv_window_h"], T["deriv_min_h"]
    LS = windows(T)
    Sh, Lg = LS
    back = Lg - 1
    ext, fpct, cvdw = T["deriv_extreme_pct"], T["deriv_funding_pct"], T["deriv_cvd_vol_window_h"]
    roll = {(k, L): Rolling(win) for k in KEYS for L in LS}
    p_top, p_tk = Pct(win), Pct(win)
    vq = {"p": Rolling(cvdw), "s": Rolling(cvdw)}
    cum = {"p": [None] * len(H.ts), "s": [None] * len(H.ts)}
    # funding percentile per settlement: rank vs the prior 90 days of settlements (>= 30 days of history)
    fts = [f[0] for f in H.funding]
    frank = []
    for i, (t, r) in enumerate(H.funding):
        j = bisect.bisect_left(fts, t - 90 * DAY)
        prior = sorted(x[1] for x in H.funding[j:i])
        ok = i > 0 and fts[j] <= t - 30 * DAY
        frank.append(bisect.bisect_left(prior, r) / len(prior) if ok and prior else None)
    atr, prev_c = None, None
    hb_v, hb_l = int(T["deriv_hb_v_days"] * 24), int(T["deriv_hb_low_days"] * 24)
    out = {}
    n = len(H.ts)
    for k in range(n):
        T_ = H.ts[k]
        # cumulative CVD (window slopes only need differences, so a running sum is enough; a gap breaks it)
        for m, qv, tb in (("p", H.qv, H.tbq), ("s", H.sqv, H.stbq)):
            d = 2 * tb[k] - qv[k] if qv[k] is not None and tb[k] is not None else None
            prev = cum[m][k - 1] if k else 0.0
            cum[m][k] = (prev if prev is not None else 0.0) + d if d is not None else None
        series = {"px": [_log(x) for x in H.px[max(0, k - back):k + 1]], "vol": [_log(x) for x in H.qv[max(0, k - back):k + 1]],
                  "oi": [_log(x) for x in H.oi[max(0, k - back):k + 1]], "acct": [_log(x) for x in H.acct[max(0, k - back):k + 1]],
                  "top": [_log(x) for x in H.top[max(0, k - back):k + 1]], "dvol": [_log(x) for x in H.dvol[max(0, k - back):k + 1]],
                  "pcvd": cum["p"][max(0, k - back):k + 1], "scvd": cum["s"][max(0, k - back):k + 1]}
        vq["p"].push(H.qv[k])   # trailing 30-day mean bar volume, current bar included
        vq["s"].push(H.sqv[k])
        mv = {m: vq[m].s / vq[m].n if vq[m].n >= 7 * 24 else None for m in ("p", "s")}
        states, slopes = {}, {}
        cached = cache.get(T_) if cache is not None else None
        for ki, key in enumerate(KEYS):
            ys = series[key]
            for li, L in enumerate(LS):
                if cached is not None:
                    sl = cached[ki * 2 + li]
                else:
                    w = ys[-L:]
                    sl = ts_slope(w, L) if len(w) == L and all(y is not None for y in w) else None
                    if sl is not None and key in ("pcvd", "scvd"):
                        base = mv["p" if key == "pcvd" else "s"]
                        sl = sl / base if base else None
                sd = roll[(key, L)].std(min_n)
                if sl is None or sd is None:
                    st = None
                else:
                    z = sl / sd
                    st = "R" if z > zt else "F" if z < -zt else "0"
                states[(key, L)] = st
                slopes[(key, L)] = sl
        if cache is not None and cached is None:
            cache[T_] = [slopes[(key, L)] for key in KEYS for L in LS]
        top_r = p_top.rank(H.top[k], min_n)
        tk4 = None
        if k >= 3 and all(H.qv[i] is not None and H.tbq[i] is not None for i in range(k - 3, k + 1)):
            sell = sum(H.qv[i] - H.tbq[i] for i in range(k - 3, k + 1))
            tk4 = sum(H.tbq[i] for i in range(k - 3, k + 1)) / sell if sell > 0 else None
        tk_r = p_tk.rank(tk4, min_n)
        fi = bisect.bisect_right(fts, T_) - 1
        fr = frank[fi] if fi >= 0 and T_ - fts[fi] <= 9 * HOUR else None
        # ATR(14, 1h), Wilder, on the Binance perp bars
        if H.px[k] is not None and H.h[k] is not None:
            tr = H.h[k] - H.l[k] if prev_c is None else max(H.h[k] - H.l[k], abs(H.h[k] - prev_c), abs(H.l[k] - prev_c))
            atr = tr if atr is None else (atr * 13 + tr) / 14
            prev_c = H.px[k]
        if T_ in want:
            s = lambda key, L, v: None if states[(key, L)] is None else states[(key, L)] in v
            # healthy bounce: the low of the last hb_low_days was set within the last hb_v_days (the V)
            vlow = v_ok = None
            if k >= hb_l - 1:
                wl = H.l[k - hb_l + 1:k + 1]
                if all(x is not None for x in wl):
                    vlow = min(wl[-hb_v:])
                    v_ok = vlow <= min(wl)
            fund_lo = None if fr is None else fr <= fpct
            fund_hi = None if fr is None else fr >= 1 - fpct
            top_x = None if top_r is None else (top_r >= 1 - ext or top_r <= ext)
            tk_x = None if tk_r is None else tk_r >= 1 - ext
            R = {
                "B1": _and(s("px", Sh, "F"), s("scvd", Sh, "F")),
                "B2": _and(s("px", Lg, "F"), s("oi", Lg, "R"), s("pcvd", Lg, "F")),
                "B3": _and(s("px", Lg, "F"), s("acct", Lg, "R"), s("vol", Lg, "F")),
                "C1": _and(s("px", Sh, "F"), s("oi", Sh, "F"), s("pcvd", Sh, "R")),
                "C2": _and(s("px", Lg, "0"), s("oi", Lg, "R"), fund_lo),
                "S1": _and(s("px", Lg, "R"), s("oi", Lg, "R"), s("acct", Lg, "F")),
                "S2": _and(s("px", Sh, "R"), s("scvd", Sh, "R")),
                "S3": _and(s("px", Sh, "R"), s("dvol", Sh, "R")) if H.coin == "BTC" else False,
                "D1": _and(s("px", Lg, "F"), s("oi", Lg, "R")),
                "D2": _and(s("px", Lg, "0"), s("oi", Lg, "R"), fund_hi, s("acct", Lg, "R")),
                "D3": _and(s("px", Lg, "0R"), s("scvd", Lg, "F")),
                "SZ": _or(top_x, _and(s("px", Lg, "F"), s("acct", Lg, "F"), _or(s("vol", Lg, "F"), s("oi", Lg, "F"))), tk_x),
            }
            R["HB"] = _and(v_ok, s("px", Sh, "R"), s("oi", Sh, "F"), s("scvd", Sh, "R"))
            if R["HB"] and any(R[b] is True for b in ("B1", "B2", "B3")):
                R["HB"] = False
            out[T_] = {"known": H.px[k] is not None, "rules": R, "atr1h": atr, "vlow": vlow, "px": H.px[k],
                       "states": {f"{key}{L}": states[(key, L)] for key in KEYS for L in LS},
                       "top_rank": top_r, "taker4h_rank": tk_r, "funding_rank": fr}
        for key in KEYS:
            for L in LS:
                roll[(key, L)].push(slopes[(key, L)])
        p_top.push(H.top[k])
        p_tk.push(tk4)
    return out


def encode(res):
    """Compact storage: one char per rule (1 fired, 0 not, ? unknown) + '|' + atr1h."""
    if res is None:
        return None
    r = "".join("1" if res["rules"][k] is True else "0" if res["rules"][k] is False else "?" for k in RULES)
    f = lambda x: "" if x is None else repr(x)
    return f"{r}|{f(res['atr1h'])}|{'K' if res['known'] else 'U'}|{f(res.get('vlow'))}|{f(res.get('px'))}"


def decode(s):
    if not s:
        return None
    parts = s.split("|") + ["", ""]
    r, a, kn, vl, p = parts[:5]
    rules = {k: None for k in RULES}
    rules.update({k: True if ch == "1" else False if ch == "0" else None for k, ch in zip(RULES, r)})
    return {"rules": rules, "atr1h": float(a) if a else None, "known": kn == "K",
            "vlow": float(vl) if vl else None, "px": float(p) if p else None}


def apply(side, D, mode):
    """The layer's verdict for a zone that passed the engine and the trade-quality gate.
    mode: 'b13' (BUY_ZONE blocks only) or 'full'. Returns (blocked_by, confirmed_by, size_mult, widen, unknown, note)."""
    if D is None or not D["known"]:
        return [], [], 1.0, False, True, "derivatives layer inert (no Binance perp data)"
    R = D["rules"]
    if side == "long":
        blocks, confirms = ["B1", "B2", "B3"], (["C1", "C2"] if mode == "full" else [])
    else:
        blocks, confirms = (["S1", "S2", "S3"], ["D1", "D2", "D3"]) if mode == "full" else ([], [])
    if not blocks:
        return [], [], 1.0, False, False, "derivatives layer off for shorts in this mode"
    blocked = [b for b in blocks if R[b] is True]
    unknown = any(R[x] is None for x in blocks + confirms)
    if blocked:
        return blocked, [], 0.0, False, unknown, "blocked by " + ", ".join(blocked)
    if mode != "full":
        return [], [], 1.0, False, unknown, "not blocked"
    conf = [x for x in confirms if R[x] is True]
    size = 1.0 if conf else None  # plain zone: size multiplier from config, applied by the caller
    widen = R["SZ"] is True
    return [], conf, size, widen, unknown, ("confirmed by " + ", ".join(conf)) if conf else "plain (not confirmed)"
