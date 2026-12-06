#!/usr/bin/env python3
"""
Petty Larceny readings — Hedera port.

Implements EXACTLY the formulas in hubX/Petty_Larceny_Formulas.md for the nine
readings required by the meme-hedera spec:
  Wake, Current Heat, Continuation, Short-Term Fade, Extension, Pace Ignition,
  Exhaustion, Buy Juice (blocks scaled 5x60 -> 5x20 per spec), Liquidity Deep Check.

Faithfulness notes (kept honest, per the source doc):
- The doc states NO locked combined verdict exists (Channel R combination was
  dropped; Channel 3 final verdict = "NONE, human decides"). Therefore this
  module computes the nine readings precisely and provides a LABEL only as a
  transparent triage overlay derived strictly from the doc's own locked
  positive-thresholds + shape names. The label is a hint for a human operator,
  not a "final Petty Larceny verdict."
- Buy Juice block size is 20 canonical trades (spec) instead of the doc's 60.
  The doc's numeric constants (calibrated at 60-trade blocks / SOL) are kept
  as-is; only the block size changes. This is a known calibration caveat.
- A reading returns "UNRESOLVED" when its inputs are too thin to evaluate
  (the doc's own UNRESOLVED conventions), never a guess.
"""
import math
from statistics import median


# ---------- generic helpers ----------

def _clip(x, lo, hi):
    return max(lo, min(hi, x))


def _sigma(x):
    return 1.0 / (1.0 + math.exp(-x))


def _lad(x, pts, floor=None, ceil=None):
    """Piecewise-linear anchor ladder. pts = [(x,y),...] ascending.
    floor = value for x below first anchor (default first y);
    ceil  = value for x above last anchor (default last y, usually 1)."""
    if not pts:
        return 0.0
    if x <= pts[0][0]:
        return (floor if floor is not None else pts[0][1])
    if x >= pts[-1][0]:
        return (ceil if ceil is not None else pts[-1][1])
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        if x0 <= x <= x1:
            f = 0.0 if x1 == x0 else (x - x0) / (x1 - x0)
            return y0 + f * (y1 - y0)
    return pts[-1][1]


def theil_slope(t_z):
    """Timestamp-aware Theil-Sen slope, units per unit of t. t_z = [(t, z)]."""
    n = len(t_z)
    if n < 2:
        return None
    s = []
    for i in range(n):
        ti, zi = t_z[i]
        for j in range(i + 1, n):
            tj, zj = t_z[j]
            dt = tj - ti
            if dt > 1e-9:
                s.append((zj - zi) / dt)
    return median(s) if s else None


def coherence(t_z):
    """Upward coherence C = sum(t_j-t_i)[z_j>z_i] / sum(t_j-t_i)."""
    n = len(t_z)
    if n < 2:
        return None
    num = 0.0
    den = 0.0
    for i in range(n):
        ti, zi = t_z[i]
        for j in range(i + 1, n):
            tj, zj = t_z[j]
            dt = tj - ti
            den += dt
            if zj > zi:
                num += dt
    return (num / den) if den > 0 else None


def hampel_values(z, window=5):
    """Hampel filter on a plain value list (doc: '5-bin Hampel-cleaned' =>
    default window 5, odd; half-width k = window // 2). A point beyond
    1.5 * 1.4826 * MAD from the window median is replaced by the window
    median."""
    n = len(z)
    if n == 0:
        return []
    k = max(1, window // 2)
    out = list(z)
    for i in range(n):
        lo = max(0, i - k)
        hi = min(n, i + k + 1)
        win = z[lo:hi]
        if len(win) < 3:
            continue
        med = median(win)
        mad = median([abs(v - med) for v in win])
        if mad > 0 and abs(z[i] - med) > 1.5 * 1.4826 * mad:
            out[i] = med
    return out


def hampel(t_z, window=5):
    """Hampel clean on [(t, z)]; returns [(t, z_clean)]."""
    clean = hampel_values([p for _, p in t_z], window)
    return [(t, clean[i]) for i, (t, _) in enumerate(t_z)]


def bin_price_path(price, now, n_bins=40, bin_secs=180):
    """Last-price path over the n_bins most recent COMPLETED bins.
    Returns [(pos, ts, px)] oldest->newest; leading bins before the first
    observation are dropped. pos 0 = oldest bin, n_bins-1 = newest."""
    end = (int(now) // bin_secs) * bin_secs
    start = end - n_bins * bin_secs
    pts = sorted(price, key=lambda x: x[0])
    out = []
    j = 0
    last = None
    for i in range(n_bins):
        b_end = start + (i + 1) * bin_secs
        while j < len(pts) and pts[j][0] < b_end:
            if pts[j][1] and pts[j][1] > 0:
                last = pts[j][1]
            j += 1
        if last is not None:
            out.append((i, start + i * bin_secs, last))
    return out


def cleaned_bin_path(price, now, n_bins=40, bin_secs=180):
    """5-bin Hampel-cleaned log-price bin path (doc Extension preprocessing):
    returns [(pos, ts, z)] oldest->newest."""
    path = bin_price_path(price, now, n_bins, bin_secs)
    if not path:
        return []
    clean = hampel_values([math.log(p) for _, _, p in path], 5)
    return [(pos, ts, zv) for (pos, ts, p), zv in zip(path, clean)]


def _logprice(t_z):
    return [(t, math.log(max(p, 1e-12))) for t, p in t_z if p and p > 0]


# ---------- data binning ----------

def build_bins(trades, now, n_bins=40, bin_secs=180):
    """Align n_bins completed 3m bins ending at the last bin boundary before `now`.
    Returns list (index 0..n_bins-1 oldest->newest) of dicts:
      {t0, t1, n, buys, sells, vol_usd, buy_usd, sell_usd}
    trade = (t, side, usd)."""
    end = (int(now) // bin_secs) * bin_secs  # last completed bin boundary
    start = end - n_bins * bin_secs
    bins = [{"t0": start + i * bin_secs, "t1": start + (i + 1) * bin_secs,
             "n": 0, "buys": 0, "sells": 0,
             "vol_usd": 0.0, "buy_usd": 0.0, "sell_usd": 0.0}
            for i in range(n_bins)]
    for t, side, usd in trades:
        if t < start or t >= end:
            continue
        idx = (int(t) - start) // bin_secs
        if 0 <= idx < n_bins:
            b = bins[idx]
            b["n"] += 1
            if side == "buy":
                b["buys"] += 1
                b["buy_usd"] += usd
            else:
                b["sells"] += 1
                b["sell_usd"] += usd
            b["vol_usd"] += usd
    return bins


def price_window(price, now, span_secs):
    """Price points in [now-span, now], ascending."""
    lo = now - span_secs
    return [(t, p) for t, p in price if lo <= t <= now and p and p > 0]


def trades_window(trades, now, span_secs):
    lo = now - span_secs
    return [tr for tr in trades if now - span_secs <= tr[0] <= now]


# ---------- 1. CHANNEL A — WAKE-UP V2 ----------

def wake(price, now):
    """H = S*C ; reliability R = n*tau ; PROMOTED iff H>=0.50 and R>=0.16.
    Returns dict with H, R, state, S, C. UNRESOLVED if <2 observations."""
    obs = price_window(price, now, 40 * 60)
    z = _logprice(obs)
    if len(z) < 2:
        return {"value": "UNRESOLVED", "reason": "too few price observations yet",
                "_detail": "fewer than 2 price obs in 40m (have %d)" % len(z)}
    slope = theil_slope(z)  # per second
    if slope is None:
        return {"value": "UNRESOLVED", "reason": "no valid pairs"}
    slope_min = slope * 60.0
    S = max(0.0, math.tanh(slope_min / 0.006))
    C = coherence(z) or 0.0
    H = S * C
    # reliability
    t1, tn = z[0][0], z[-1][0]
    T = tn - t1
    if T <= 0:
        R = 0.0
    else:
        deltas = [z[i + 1][0] - z[i][0] for i in range(len(z) - 1)]
        ss = sum(d * d for d in deltas)
        Neff = 1.0 + (T * T) / ss if ss > 0 else 1.0
        n = Neff / (Neff + 10.0)
        tau = T / (T + 20.0 * 60.0)  # 20 minutes
        R = n * tau
    state = "PROMOTED" if (H >= 0.50 and R >= 0.16) else ("WATCHING" if H > 0 else "EXPIRED")
    return {"value": round(H, 4), "H": round(H, 4), "R": round(R, 4),
            "S": round(S, 4), "C": round(C, 4), "state": state,
            "n_obs": len(z), "slope_min": round(slope_min, 5)}


# ---------- 2. PACE_IGNITION ----------

_PACE_U = [(0.10, 0.0), (0.20, 0.04), (0.40, 0.10), (0.60, 0.18), (0.80, 0.27),
           (1.00, 0.36), (1.30, 0.48), (1.60, 0.58), (2.00, 0.70), (2.50, 0.82),
           (3.00, 0.90), (10.0, 1.0)]
_PACE_A = [(0.50, 0.0), (1.00, 0.03), (1.50, 0.07), (2.00, 0.12), (2.70, 0.20),
           (4.00, 0.35), (5.20, 0.50), (7.00, 0.75), (9.00, 0.90), (100.0, 1.0)]


def _quad_fit(xs, ys):
    # least squares y = a + b t + c t^2  (returns a,b,c)
    n = len(xs)
    if n < 3:
        return None
    s0 = n
    s1 = sum(xs)
    s2 = sum(x * x for x in xs)
    s3 = sum(x ** 3 for x in xs)
    s4 = sum(x ** 4 for x in xs)
    y0 = sum(ys)
    y1 = sum(x * y for x, y in zip(xs, ys))
    y2 = sum(x * x * y for x, y in zip(xs, ys))
    # solve 3x3
    M = [[s0, s1, s2], [s1, s2, s3], [s2, s3, s4]]
    V = [y0, y1, y2]
    sol = _gauss(M, V)
    if sol is None:
        return None
    a, b, c = sol
    return a, b, c


def _lin_fit(xs, ys):
    n = len(xs)
    if n < 2:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return None
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
    a = my - b * mx
    return a, b


def _gauss(M, V):
    n = len(M)
    A = [row[:] + [V[i]] for i, row in enumerate(M)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(A[r][i]))
        if abs(A[p][i]) < 1e-12:
            return None
        A[i], A[p] = A[p], A[i]
        for r in range(n):
            if r != i and A[r][i] != 0:
                f = A[r][i] / A[i][i]
                for c in range(i, n + 1):
                    A[r][c] -= f * A[i][c]
    return [A[i][n] / A[i][i] for i in range(n)]


def pace_ignition(bins):
    """P_core in [0,1]; positive iff >= 0.40. Price not used."""
    xs = []
    ys = []
    for i, b in enumerate(bins):
        t = -1.0 + (2.0 / (len(bins) - 1)) * i  # normalize to [-1,1]
        xs.append(t)
        ys.append(math.log(1 + b["n"]))
    q = _quad_fit(xs, ys)
    if q is None:
        return {"value": "UNRESOLVED", "reason": "insufficient bins"}
    a, b, c = q
    mR = b + 2 * c
    U = max(0.0, mR)
    A = max(0.0, 4 * c)
    # quadratic-fit improvement
    lin = _lin_fit(xs, ys)
    eps = 1e-9
    if lin is not None:
        la, lb = lin
        Llin = sum((y - (la + lb * x)) ** 2 for x, y in zip(xs, ys))
        Lquad = sum((y - (a + b * x + c * x * x)) ** 2 for x, y in zip(xs, ys))
        Q = _clip((Llin - Lquad) / (Llin + eps), 0, 1)
    else:
        Q = 0.0
    XR = median([bins[i]["n"] for i in range(32, 40)]) if len(bins) >= 40 else 0.0
    M = 1.0 - math.exp(-XR / 8.0)
    u = _lad(U, _PACE_U, floor=0.0)
    a_n = _lad(A, _PACE_A, floor=0.0)
    Pcore = _clip(M * (u ** 1.3) * (1 + 0.6 * (a_n ** 1.2)) * (1 + 0.8 * Q), 0, 1)
    return {"value": round(Pcore, 4), "positive": Pcore >= 0.40,
            "U": round(U, 4), "A": round(A, 4), "Q": round(Q, 4), "M": round(M, 4),
            "XR": round(XR, 2)}


# ---------- 3. EXTENSION V2 ----------

_EXT_D = [(0.0, 0.0), (0.0953, 0.08), (0.1823, 0.18), (0.4055, 0.45),
          (0.5596, 0.62), (0.6931, 0.75), (0.9163, 0.88), (0.9933, 0.91),
          (5.0, 1.0)]


def _base_peak(clean):
    """clean = [(t, z)]. peak = highest z; base = lowest z preceding peak.
    Returns (base_t, base_z, peak_t, peak_z, m). m=1 if reset rule fires."""
    if not clean:
        return None
    pk_i = max(range(len(clean)), key=lambda i: clean[i][1])
    peak_t, peak_z = clean[pk_i]
    if pk_i == 0:
        return clean[0][0], clean[0][1], peak_t, peak_z, 0
    base_i = min(range(0, pk_i), key=lambda i: clean[i][1])
    base_t, base_z = clean[base_i]
    # reset rule: deepest trough after peak; retracement from peak vs base->peak
    m = 0
    after = clean[pk_i + 1:]
    if after:
        trough_i = min(range(len(after)), key=lambda i: after[i][1])
        trough_t, trough_z = after[trough_i]
        run = peak_z - base_z
        if run > 0:
            retr = (peak_z - trough_z) / run
            rises_after = any(tz[1] > trough_z for tz in after[trough_i + 1:])
            if retr >= 0.40 and rises_after:
                base_t, base_z = trough_t, trough_z
                m = 1
    return base_t, base_z, peak_t, peak_z, m


def extension(price, trades, now):
    """E_core, positive iff >= 0.15. Base/peak on the 5-bin Hampel-cleaned
    log-price BIN path (doc: 'Price preprocessing')."""
    clean = cleaned_bin_path(price, now, 40, 180)
    if len(clean) < 3:
        return {"value": "UNRESOLVED", "reason": "price path too thin"}
    bp = _base_peak([(ts, z) for _, ts, z in clean])
    if bp is None:
        return {"value": "UNRESOLVED", "reason": "no base/peak"}
    base_t, base_z, peak_t, peak_z, m = bp
    z_cur = clean[-1][2]
    D = max(0.0, z_cur - base_z)
    # Rise duration: the current run. If the reset rule moved the base to a
    # post-peak trough, the run is the new leg (trough -> now).
    if m:
        Trise = max(0.0, (now - base_t) / 60.0)  # minutes
    else:
        Trise = max(0.0, (peak_t - base_t) / 60.0)
    d = _lad(D, _EXT_D, floor=0.0)
    vT = 1.0 / (1.0 + (Trise / 60.0) ** 1.5)
    # support: non-overlapping current/prior 12m windows
    bins = build_bins(trades, now, 40, 180)
    cur = bins[-4:]
    pre = bins[-8:-4]
    Tcur = sum(b["n"] for b in cur)
    Tpre = max(1, sum(b["n"] for b in pre))
    Vcur = sum(b["vol_usd"] for b in cur)
    Vpre = sum(b["vol_usd"] for b in pre)
    Bcur = (sum(b["buys"] for b in cur) + 8) / (sum(b["n"] for b in cur) + 16)
    Bpre = (sum(b["buys"] for b in pre) + 8) / (sum(b["n"] for b in pre) + 16)
    RT = (Tcur + 0.5) / (Tpre + 0.5)
    RV = (Vcur + 0.5) / (Vpre + 0.5)
    dB = Bcur - Bpre
    t_t = math.tanh(math.log(RT) / 1.25)
    vs = math.tanh(_clip(math.log(RV), -3, 3) / 1.3)
    bc = math.tanh((Bcur - 0.5) / 0.20)
    bd = math.tanh(dB / 0.30)
    b = 0.60 * bc + 0.40 * bd
    s = 0.60 * b + 0.30 * t_t + 0.10 * vs
    q = max(0.0, -s)
    Ecore = (d ** 1.4) * (vT ** 0.7) * (1 + 0.5 * q) * (1 + 0.10 * m)
    return {"value": round(Ecore, 4), "positive": Ecore >= 0.15,
            "D": round(D, 4), "d": round(d, 4), "Trise_min": round(Trise, 1),
            "support_s": round(s, 4), "m": m, "reset": bool(m)}


# ---------- 4. EXHAUSTION V1 ----------

_EXH_R = [(0.0, 0.0), (0.0488, 0.03), (0.0953, 0.08), (0.1823, 0.18),
          (0.2624, 0.30), (0.4055, 0.48), (0.5596, 0.65), (0.6931, 0.76),
          (0.9163, 0.87), (1.2528, 0.95), (5.0, 1.0)]
_EXH_DT = [(0.0, 0.0), (0.15, 0.03), (0.47, 0.10), (0.90, 0.22), (1.50, 0.40),
           (2.30, 0.64), (2.70, 0.75), (4.10, 0.92), (5.90, 1.0)]
_EXH_DV = [(0.0, 0.0), (0.17, 0.02), (1.10, 0.10), (2.40, 0.24), (4.00, 0.47),
           (5.30, 0.67), (6.10, 0.77), (7.50, 0.92), (9.00, 1.0)]
_EXH_FT = [(0.0, 0.0), (0.01, 0.08), (0.02, 0.20), (0.04, 0.42), (0.06, 0.62),
           (0.10, 0.88), (0.13, 1.0)]
_EXH_FV = [(0.0, 0.0), (0.03, 0.08), (0.06, 0.20), (0.11, 0.42), (0.17, 0.63),
           (0.27, 0.88), (0.33, 1.0)]
_EXH_RB = [(0.0, 0.0), (0.05, 0.04), (0.10, 0.11), (0.15, 0.19), (0.20, 0.28),
           (0.25, 0.38), (0.30, 0.48), (0.35, 0.58), (0.40, 0.66), (0.45, 0.74),
           (0.50, 0.80), (0.55, 0.85), (0.60, 0.89), (1.0, 1.0)]


def _level_drop(bins, key="n", n_ref=4):
    """L_cur = median latest 4 bins (of ln(1+x)); L_ref = strongest earlier
    rolling 4-bin window. Returns (Lcur, Lref, D)."""
    y = [math.log(1 + b[key]) for b in bins]
    if len(y) < 8:
        return None
    Lcur = median(y[-4:])
    # strongest earlier rolling 4-bin window (not overlapping latest 4)
    best = -1
    for i in range(0, len(y) - 4 - 3):
        w = median(y[i:i + 4])
        if w > best:
            best = w
    Lref = max(0.0, best)
    return Lcur, Lref, max(0.0, Lref - Lcur)


def _robust_slope_last8(bins, key="n"):
    """Theil-Sen slope over latest 8 bins of ln(1+x), per bin step."""
    y = [math.log(1 + bins[i][key]) for i in range(max(0, len(bins) - 8), len(bins))]
    if len(y) < 2:
        return 0.0
    pts = [(i, y[i]) for i in range(len(y))]
    s = theil_slope(pts)
    return s if s is not None else 0.0


def exhaustion(price, trades, now):
    """E_exh in [0,1]; positive iff >= 0.40. Base/peak on the 5-bin
    Hampel-cleaned log-price bin path (Channel R 120m packet)."""
    clean = cleaned_bin_path(price, now, 40, 180)
    if len(clean) < 3:
        return {"value": "UNRESOLVED", "reason": "price path too thin"}
    bp = _base_peak([(ts, z) for _, ts, z in clean])
    if bp is None:
        return {"value": "UNRESOLVED", "reason": "no base/peak"}
    base_t, base_z, peak_t, peak_z, _ = bp
    RP = max(0.0, peak_z - base_z)
    r = _lad(RP, _EXH_R, floor=0.0)
    bins = build_bins(trades, now, 40, 180)
    dropT = _level_drop(bins, "n")
    dropV = _level_drop(bins, "vol_usd")
    if dropT is None or dropV is None:
        return {"value": "UNRESOLVED", "reason": "activity history too thin"}
    LcurT, LrefT, DT = dropT
    LcurV, LrefV, DV = dropV
    GT = _robust_slope_last8(bins, "n")
    GV = _robust_slope_last8(bins, "vol_usd")
    FT = max(0.0, -GT)
    FV = max(0.0, -GV)
    dT = _lad(DT, _EXH_DT, floor=0.0)
    dV = _lad(DV, _EXH_DV, floor=0.0)
    fT = _lad(FT, _EXH_FT, floor=0.0)
    fV = _lad(FV, _EXH_FV, floor=0.0)
    d = _clip(dT * (1 + 0.25 * dV), 0, 1)
    f = 0.60 * fT + 0.40 * fV
    Idecay = _clip(d * (1 + 0.50 * f), 0, 1)
    # demand reversal
    cur = bins[-4:]
    buys_c = sum(b["buys"] for b in cur)
    sells_c = sum(b["sells"] for b in cur)
    Bcur = (buys_c + 8) / (buys_c + sells_c + 16)
    # B_ref = buy share in the winning tx reference 4-bin window
    best_i, best_w = 0, -1
    for i in range(0, max(1, len(bins) - 4)):
        w = median([math.log(1 + bins[j]["n"]) for j in range(i, i + 4)])
        if w > best_w:
            best_w, best_i = w, i
    rb = sum(bins[j]["buys"] for j in range(best_i, best_i + 4))
    rs = sum(bins[j]["sells"] for j in range(best_i, best_i + 4))
    Bref = (rb + 8) / (rb + rs + 16)
    RB = max(0.0, Bref - Bcur)
    rB = _lad(RB, _EXH_RB, floor=0.0)
    # price retention
    z_cur = clean[-1][2]
    Pbase = math.exp(base_z)
    Ppeak = math.exp(peak_z)
    Pcur = math.exp(z_cur)
    if Ppeak > Pbase:
        Pret = _clip((Pcur - Pbase) / (Ppeak - Pbase), 0, 1)
    else:
        Pret = 1.0
    d_pi = Pret * Idecay
    TP = (peak_t - base_t) / 60.0
    mm = TP / (TP + 45.0)
    meff = r * mm
    Ebase = r * Idecay * (1 + 0.50 * rB) * (1 + 0.50 * d_pi)
    Eexh = _clip(Ebase * (1 + 0.15 * meff), 0, 1)
    return {"value": round(Eexh, 4), "positive": Eexh >= 0.40,
            "r": round(r, 4), "Idecay": round(Idecay, 4), "rB": round(rB, 4),
            "Pret": round(Pret, 4)}


# ---------- 5. CONTINUATION V1 ----------

_CONT_G = [(0.0, 0.0), (0.0003, 0.05), (0.001, 0.15), (0.002, 0.30),
           (0.004, 0.50), (0.006, 0.65), (0.010, 0.80), (0.015, 0.90),
           (0.025, 1.0)]


def continuation(price, trades, now):
    """C_cont in [0,1]; positive iff >= 0.30."""
    # price persistence: latest 24m
    obs = price_window(price, now, 24 * 60)
    if len(obs) < 3:
        return {"value": "UNRESOLVED", "reason": "price path too thin"}
    z = _logprice(obs)
    SP = theil_slope(z)  # per sec
    if SP is None:
        return {"value": "UNRESOLVED", "reason": "no valid pairs"}
    # R-channel convention: log-price slope per 3-minute bin step
    # (Short-Term Fade states "Slope units: per 3-minute bin step").
    SP_bin = SP * 180.0
    CP = coherence(z) or 0.0
    g = _lad(SP_bin, _CONT_G, floor=0.0)
    UP = g * CP
    # activity (120m bins)
    bins = build_bins(trades, now, 40, 180)
    def ret(key, div):
        y = [math.log(1 + b[key]) for b in bins]
        if len(y) < 8:
            return 0.0, 0.0
        Lcur = median(y[-4:])
        best = -1
        for i in range(0, len(y) - 4 - 3):
            w = median(y[i:i + 4])
            if w > best:
                best = w
        Lref = max(0.0, best)
        R = min(1.0, math.exp(Lcur - Lref))
        rho = min(1.0, Lref / div)
        return rho, R
    rhoT, RT = ret("n", 2.0)
    rhoV, RV = ret("vol_usd", 3.0)
    UA = 0.65 * rhoT * RT + 0.35 * rhoV * RV
    # demand
    cur = bins[-4:]
    bc = sum(b["buys"] for b in cur)
    sc = sum(b["sells"] for b in cur)
    Bcur = (bc + 8) / (bc + sc + 16)
    best_i, best_w = 0, -1
    for i in range(0, max(1, len(bins) - 4)):
        w = median([math.log(1 + bins[j]["n"]) for j in range(i, i + 4)])
        if w > best_w:
            best_w, best_i = w, i
    rb = sum(bins[j]["buys"] for j in range(best_i, best_i + 4))
    rs = sum(bins[j]["sells"] for j in range(best_i, best_i + 4))
    Bref = (rb + 8) / (rb + rs + 16)
    dB = Bcur - Bref
    b = max(0.0, math.tanh((Bcur - 0.5) / 0.12))
    f = _clip(1 + 1.5 * dB, 0, 1)
    UB = b * f
    # move hold + integrity gate (base/peak on cleaned 120m bin path)
    zfull = cleaned_bin_path(price, now, 40, 180)
    bp = _base_peak([(ts, z) for _, ts, z in zfull])
    if bp is None:
        Rhold = 1.0
    else:
        base_t, base_z, peak_t, peak_z, _ = bp
        Pbase, Ppeak = math.exp(base_z), math.exp(peak_z)
        Pcur = math.exp(zfull[-1][2])
        Rhold = _clip((Pcur - Pbase) / (Ppeak - Pbase), 0, 1) if Ppeak > Pbase else 1.0
    if Rhold < 0.30:
        GM = 0.0
    elif Rhold < 0.40:
        GM = (Rhold - 0.30) / 0.10
    else:
        GM = 1.0
    vals = sorted([UP, UA, UB], reverse=True)
    x2 = vals[1]
    Ccont = GM * x2
    return {"value": round(Ccont, 4), "positive": Ccont >= 0.30,
            "UP": round(UP, 4), "UA": round(UA, 4), "UB": round(UB, 4),
            "GM": round(GM, 4), "SP_per_bin": round(SP_bin, 6)}


# ---------- 8. SHORT_TERM_FADE V1 ----------

def short_term_fade(price, now):
    """F; positive iff >= 0.25. Price only, per doc: Theil-Sen cleaned
    log-price slopes over bins 28-35 (prior, 1-indexed) vs 36-39 (current),
    slope units per 3-minute bin step."""
    path = cleaned_bin_path(price, now, 40, 180)
    if not path:
        return {"value": "UNRESOLVED", "reason": "price path too thin"}
    # doc's 1-indexed bins 28-35 -> 0-indexed 27..34 ; 36-39 -> 35..38
    prior = [(pos, z) for pos, ts, z in path if 27 <= pos <= 34]
    cur = [(pos, z) for pos, ts, z in path if 35 <= pos <= 38]
    if len(prior) < 2 or len(cur) < 2:
        return {"value": "UNRESOLVED", "reason": "insufficient price bins"}
    prior_s = theil_slope(prior)
    cur_s = theil_slope(cur)
    if prior_s is None or cur_s is None:
        return {"value": "UNRESOLVED", "reason": "no valid slope pairs"}
    if prior_s < 0.010:
        return {"value": round(0.0, 4), "positive": False,
                "reason": "the earlier move was too small to fade from",
                "_detail": "prior move not eligible (S_prior %.5f < 0.010)" % prior_s,
                "S_prior": round(prior_s, 5), "S_now": round(cur_s, 5)}
    if cur_s < 0:
        F = 1.0
    else:
        F = 1.0 - (max(0.0, cur_s) / prior_s)
    return {"value": round(F, 4), "positive": F >= 0.25,
            "S_prior": round(prior_s, 5), "S_now": round(cur_s, 5)}


# ---------- Buy Juice (Channel 3 #1), scaled 5x20 ----------

def buy_juice(trades, now, M, L):
    """BJ in [0,1]. 5 sequential blocks x 20 canonical trades = 100 latest.
    UNRESOLVED if all blocks stale (no usable recent flow). Price not used."""
    if not M or M <= 0 or not L or L <= 0:
        return {"value": "UNRESOLVED", "reason": "M or L missing"}
    # canonical trades: one per (tx) net action. Our swaps table is already one
    # row per (tx, pool, token) net action; use the most recent 100 by ts.
    tr = sorted([t for t in trades if t[0] <= now], key=lambda x: x[0])
    tr = tr[-100:]
    if len(tr) < 20:
        return {"value": "UNRESOLVED", "reason": "too few trades to measure buying pressure",
                "_detail": "<20 canonical trades available (have %d)" % len(tr)}
    # build 5 blocks of 20, newest block = block 5 (index 4)
    blocks = []
    for bi in range(4, -1, -1):
        seg = tr[bi * 20:(bi + 1) * 20]
        if not seg:
            blocks.append(None)
            continue
        B = sum(u for _, s, u in seg if s == "buy")
        S = sum(u for _, s, u in seg if s == "sell")
        N = B - S
        Np = max(N, 0.0)
        t0, t1 = seg[0][0], seg[-1][0]
        dt = max(t1 - t0, 1.0)
        blocks.append({"B": B, "S": S, "Np": Np, "dt": dt,
                       "n": len(seg), "t1": t1})
    K = 5
    ages = [now - (b["t1"] if b else now + 1e9) for b in blocks]
    E = []
    for bi in range(K):
        b = blocks[bi]
        if b is None:
            E.append(0.0)
        elif (now - b["t1"]) > 60 * 60.0:
            E.append(0.0)
        else:
            E.append(min(b["n"] / 20.0, 1.0))
    if sum(E) <= 0:
        return {"value": "UNRESOLVED", "reason": "no recent trading to measure buying pressure",
                "_detail": "all blocks stale (>60m) or empty"}
    # direction (whole 100)
    Bt = sum(b["B"] for b in blocks if b)
    St = sum(b["S"] for b in blocks if b)
    eps = 1e-9
    D = max((Bt - St) / (Bt + St + eps), 0.0)
    gD = 1.0 / (1.0 + math.exp(-25 * (D - 0.06)))
    # capital significance + flow intensity per block
    def sig(Np):
        rM = Np / M
        rL = Np / L
        SM = 1.0 - math.exp(-rM / 0.00757)
        SL = 1.0 - math.exp(-rL / 0.02478)
        return (SM ** 0.60) * (SL ** 0.40)
    X = []
    Qs = []
    for bi in range(K):
        b = blocks[bi]
        if b is None:
            X.append(0.0); Qs.append(0.0); continue
        Ssig = sig(b["Np"])
        Ii = (1.0 + b["dt"] / 194.0) ** (-0.60)
        Xi = Ssig * Ii
        X.append(Xi)
        Qs.append(_sigma((Xi - 0.1264) / 0.1319))
    w = [math.exp(-0.20 * (K - 1 - i)) for i in range(K)]
    den = sum(w[i] * E[i] for i in range(K))
    if den <= 0:
        return {"value": "UNRESOLVED", "reason": "no weighted evidence"}
    R = sum(w[i] * E[i] * Qs[i] for i in range(K)) / den
    # continuity
    num = 0.0
    dnum = 0.0
    for i in range(1, K):
        sq = math.sqrt(w[i - 1] * w[i])
        num += sq * math.sqrt(E[i - 1] * E[i]) * math.sqrt(Qs[i - 1] * Qs[i])
        dnum += sq * math.sqrt(E[i - 1] * E[i])
    C = (num / dnum) if dnum > 0 else 0.0
    # maintenance: mu_new vs mu_old (recent vs older block N+ mean)
    newN = [blocks[i]["Np"] for i in (3, 4) if blocks[i]]
    oldN = [blocks[i]["Np"] for i in (0, 1, 2) if blocks[i]]
    eps2 = 1e-9
    mu_new = (sum(newN) / len(newN)) if newN else 0.0
    mu_old = (sum(oldN) / len(oldN)) if oldN else 0.0
    rho = (mu_new + eps2) / (mu_old + eps2)
    if rho < 1:
        Hm = rho ** 1.5
    else:
        Hm = 1 + 0.35 * (1 - math.exp(-1.2 * (rho - 1)))
    Hm = min(Hm, 1.5)
    P = min(1.0, (R ** 0.40) * (C ** 0.40) * (Hm ** 0.20))
    gP = 1.0 / (1.0 + math.exp(-15 * (P - 0.327)))
    # current feed: latest two blocks, relative weights newest/prior = 1.0 / 0.6
    # F is a weighted mean of X (raw significance*intensity); the doc's 0.1264
    # offset is applied to X, not to the already-sigmoided Q.
    F = 0.0
    fw = 0.0
    for i, wi in ((4, 1.0), (3, 0.6)):
        if blocks[i] and E[i] > 0:
            F += wi * X[i]
            fw += wi
    A = (F / fw) if fw > 0 else 0.0
    A_sig = _sigma((A - 0.1264) / 0.1500)
    gA = 1.0 / (1.0 + math.exp(-15 * (A_sig - 0.301)))
    # capital significance scalar S (overall)
    Soverall = sig(max(Bt - St, 0.0))
    S = Soverall
    gS = 1.0 / (1.0 + math.exp(-25 * (S - 0.08)))
    BJraw = (S ** 0.35) * (P ** 0.30) * (D ** 0.15) * (A_sig ** 0.20)
    BJ = BJraw * gS * gP * gA * gD
    return {"value": round(_clip(BJ, 0, 1), 4),
            "D": round(D, 4), "R": round(R, 4), "C": round(C, 4),
            "P": round(P, 4), "A": round(A_sig, 4), "S": round(S, 4),
            "n_blocks_active": sum(1 for e in E if e > 0)}


# ---------- Liquidity Deep Check (Channel 3 #3) ----------

def liquidity_deep_check(M, L, vol30, lp):
    """LD = Q_M^0.30 * Q_V^0.30 * S_L^0.40. UNRESOLVED if M or L invalid."""
    if not M or M <= 0 or not L or L <= 0:
        return {"value": "UNRESOLVED", "reason": "M or L missing/invalid"}
    QM = 1.0 - math.exp(-((L / M)) / 0.3196)
    V30 = vol30 or 0.0
    QV = 1.0 - math.exp(-((L / V30) / 600.30) if V30 > 0 else 0.0)
    r = {}
    for t in (5, 15, 30):
        added = lp.get("added", {}).get(t, 0.0)
        removed = lp.get("removed", {}).get(t, 0.0)
        Nt = max(0.0, removed - added)
        r[t] = L / (L + Nt) if (L + Nt) > 0 else 1.0
    SL = (r[5] ** 0.20) * (r[15] ** 0.30) * (r[30] ** 0.50)
    LD = (QM ** 0.30) * (QV ** 0.30) * (SL ** 0.40)
    return {"value": round(LD, 4), "QM": round(QM, 4), "QV": round(QV, 4),
            "SL": round(SL, 4), "r5": round(r[5], 4), "r15": round(r[15], 4),
            "r30": round(r[30], 4)}


# ---------- Current Heat (Channel 3 #7): display only ----------

def current_heat(price, now):
    """H = S*C over 40m. Display only (no pass/fail)."""
    w = wake(price, now)
    if w.get("value") == "UNRESOLVED":
        return {"value": "UNRESOLVED", "reason": w.get("reason")}
    return {"value": w["H"], "R": w["R"], "S": w["S"], "C": w["C"],
            "n_obs": w["n_obs"]}


# ---------- assemble all nine + label overlay ----------

def compute_all(price, trades, now, M, L, vol30, lp):
    """Returns dict: readings {name: {...}}, flags, label, label_reason."""
    r = {}
    r["Wake"] = wake(price, now)
    r["Current Heat"] = current_heat(price, now)
    r["Continuation"] = continuation(price, trades, now)
    r["Short-Term Fade"] = short_term_fade(price, now)
    r["Extension"] = extension(price, trades, now)
    r["Pace Ignition"] = (lambda b: pace_ignition(b))(build_bins(trades, now, 40, 180))
    r["Exhaustion"] = exhaustion(price, trades, now)
    r["Buy Juice"] = buy_juice(trades, now, M, L)
    r["Liquidity Deep Check"] = liquidity_deep_check(M, L, vol30, lp)

    def pos(name, key="positive"):
        v = r[name].get("value")
        if v == "UNRESOLVED":
            return None
        return bool(r[name].get(key, False))

    wake_promoted = (r["Wake"].get("value") != "UNRESOLVED"
                     and r["Wake"].get("state") == "PROMOTED")
    pace_p = pos("Pace Ignition")
    ext_p = pos("Extension")
    exh_p = pos("Exhaustion")
    cont_p = pos("Continuation")
    fade_p = pos("Short-Term Fade")

    flags = {"wake": wake_promoted, "pace": pace_p, "ext": ext_p,
             "exh": exh_p, "cont": cont_p, "fade": fade_p}
    label, lreason = _label(r, flags)
    return {"readings": r, "flags": flags, "label": label, "label_reason": lreason}


def _label(r, f):
    """Pre-pivot SHAPE classification using ONLY the doc's locked thresholds
    and shape names (SUPPORTED_MOMENTUM/OVERHEATED/HEALTHY_CONSOLIDATION/
    EXHAUSTED). Returns one of: HOT, HOT_STRETCHED, COOLING, COOLED, WAIT,
    NO_DATA. UNTRUSTED is NOT a shape — it is the poller's trust-check label
    and never appears here.
    - no positive pattern + some readings UNRESOLVED -> NO_DATA
    - no positive pattern + all readings resolved   -> WAIT
    - positives but no locked shape matched         -> WAIT"""
    def ev(name):
        return r[name].get("value") != "UNRESOLVED"
    price_ok = ev("Wake") or ev("Current Heat") or ev("Short-Term Fade")
    if not price_ok:
        return "NO_DATA", "insufficient price observations to form any reading"
    n_unres = sum(1 for v in r.values() if v.get("value") == "UNRESOLVED")
    any_pos = any(v for v in f.values())
    # EXHAUSTED -> COOLED
    if f["exh"] and not f["cont"] and not f["pace"]:
        return "COOLED", "EXHAUSTION+ with no Continuation+/Pace+ (doc: EXHAUSTED shape)"
    # OVERHEATED -> HOT_STRETCHED
    if f["ext"] and (f["pace"] or f["cont"] or f["wake"]):
        return "HOT_STRETCHED", "EXTENSION+ with momentum present (doc: OVERHEATED shape)"
    # HEALTHY_CONSOLIDATION -> COOLING
    if f["fade"] and not f["exh"]:
        return "COOLING", "SHORT_TERM_FADE+ without Exhaustion+ (doc: HEALTHY_CONSOLIDATION)"
    # SUPPORTED_MOMENTUM -> HOT
    if (f["wake"] or f["pace"]) and f["cont"] and not f["ext"] and not f["exh"] and not f["fade"]:
        return "HOT", "Wake+/Pace+ with Continuation+ and no Extension/Exhaustion/Fade (doc: SUPPORTED_MOMENTUM)"
    if not any_pos:
        if n_unres >= 1:
            return "NO_DATA", "no positive pattern and %d/9 readings UNRESOLVED (insufficient data to call a shape)" % n_unres
        return "WAIT", "all 9 readings resolved, no positive pattern triggered"
    return "WAIT", "positive reading(s) present (%s) but no locked shape matched" % ", ".join(k for k, v in f.items() if v)
