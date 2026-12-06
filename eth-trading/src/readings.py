"""Momentum + trade-flow readings, implemented from Petty_Larceny_Formulas.md.
Every reading returns a dict with `value`, `positive` (bool or None) and `status` ("OK" | "UNRESOLVED") plus its inputs.
Where the source formula leaves a detail open, the choice is named in INTERPRETATIONS (shown in REPORT.md)."""
import math, statistics, time
from collections import defaultdict

EPS = 1e-12
BIN_S = 180          # 3-minute bins
NBINS = 40           # 40 x 3m = 120m packet

INTERPRETATIONS = [
    "Bins: 40 x 3m ending at calc time. Bin price = close (last canonical trade's USD execution price in the bin); "
    "empty bins have no price (never carried forward).",
    "Canonical trade = one transaction's net economic action on the authoritative pool (legs in one tx collapse; "
    "net token flow sets buy/sell; USD = |sum of signed USD|).",
    "Wake / Current Heat use the 2-minute on-chain pool price observations (price_obs) of the current epoch only.",
    "Continuation U_P and Price-Advance slopes are log-price per minute (same unit as Channel A's 0.006); "
    "Short-Term Fade slopes are per 3-minute bin step, as the formula states.",
    "Current activity level = median of the latest 4 bins of ln(1+x); reference = the strongest earlier rolling "
    "4-bin median that does not overlap the current window.",
    "Base/peak: peak = highest cleaned (5-bin Hampel, 3 MAD) price in the packet; base = lowest cleaned price before it. "
    "Extension reset: when it fires, base = trough and peak = highest price after the trough.",
    "Extension stretch anchors (10% -> .08 ...) are applied to D = ln(P/P_base) read as a fraction; 'extreme' = 300%.",
    "Extension support windows: current = latest 4 bins, prior = the 4 bins before; support counts as insufficient "
    "(q = 0) when the two windows hold fewer than 6 canonical trades.",
    "Ladders: piecewise-linear between anchors; 'extreme -> 1' is placed at 1.5x the last named anchor; "
    "Exhaustion r_B '.60+ -> .89 -> 1' runs .89 at .60 to 1 at 1.0.",
    "Pace Ignition: bin centres mapped to t in [-1, 1] (1 unit = 1 h); losses are sums of squared residuals.",
    "Buy Juice / Liquidity Deep Check: M = GMGN market cap (latest observation, provenance kept), L = authoritative "
    "pool USD value from on-chain reserves. Blocks are built from the newest 300 canonical trades, oldest block first; "
    "only the newest block may be partial. Block significance uses that block's N_i+; per-block dt = first-to-last "
    "trade seconds. Maintenance mu = mean X of the newest two blocks vs the older blocks; Current Feed F = 1.0/0.6 "
    "weighted X of the newest two blocks. Aggregate N+ = max(sum B - sum S, 0) over non-stale blocks.",
    "Liquidity pulled (LP) for Deep Check uses decoded Mint/Burn USD: net removed = max(0, burns - mints) per horizon.",
]


# ---------------- small helpers ----------------
def ladder(x, pts):
    """Piecewise-linear interpolation; pts = [(x, y), ...] ascending; clamps outside."""
    if x is None:
        return None
    if x <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


def ext(pts, last_y=1.0):
    """Append the 'extreme -> 1' anchor at 1.5x the last named x."""
    return pts + [(pts[-1][0] * 1.5, last_y)]


def theil_sen(ts, zs):
    sl = [(zs[j] - zs[i]) / (ts[j] - ts[i]) for i in range(len(ts)) for j in range(i + 1, len(ts)) if ts[j] != ts[i]]
    return statistics.median(sl) if sl else None


def coherence(ts, zs):
    num = den = 0.0
    for i in range(len(ts)):
        for j in range(i + 1, len(ts)):
            dt = ts[j] - ts[i]
            den += dt
            if zs[j] > zs[i]:
                num += dt
    return num / den if den else None


def sig(x):
    return 1 / (1 + math.exp(-max(-60, min(60, x))))


def clip(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def unresolved(why, detail=None, **kw):
    """why: plain words for outputs (no reading values or gates). detail: the numbers, kept internal (DB, logs);
    keys starting with _detail are stripped from verdicts.json."""
    return dict(status="UNRESOLVED", value=None, positive=None, why=why, _detail=detail or why, **kw)


def hampel(vals, k=2, nsig=3.0):
    out = list(vals)
    for i in range(len(vals)):
        if vals[i] is None:
            continue
        w = [v for v in vals[max(0, i - k): i + k + 1] if v is not None]
        if len(w) < 3:
            continue
        med = statistics.median(w)
        mad = statistics.median([abs(v - med) for v in w]) * 1.4826
        if mad > 0 and abs(vals[i] - med) > nsig * mad:
            out[i] = med
    return out


# ---------------- data preparation ----------------
def canonical_trades(swaps):
    """swaps: rows ordered by block/log with side, token_amount, usd_value, exec_price_usd, block_ts, tx_hash, origin."""
    by = {}
    for s in swaps:
        k = (s["tx_hash"], s.get("pool"))     # per pool: an arb across two read pools stays a buy + a sell, not a net 0
        sign = 1 if s["side"] == "buy" else -1
        t = by.setdefault(k, dict(ts=s["block_ts"], block=s["block"], net_tok=0.0, net_usd=0.0, price=None, origin=s["origin"]))
        t["net_tok"] += sign * s["token_amount"]
        t["net_usd"] += sign * (s["usd_value"] or 0.0)
        t["price"] = s["exec_price_usd"] or t["price"]
    out = []
    for t in by.values():
        if t["net_tok"] == 0:
            continue
        t["side"] = "buy" if t["net_tok"] > 0 else "sell"
        t["usd"] = abs(t["net_usd"])
        out.append(t)
    return sorted(out, key=lambda t: (t["block"], t["ts"]))


def make_bins(trades, now):
    start = now - NBINS * BIN_S
    bins = [dict(tx=0, vol=0.0, buys=0, sells=0, price=None, t=(start + (k + 0.5) * BIN_S - now) / 60.0)
            for k in range(NBINS)]
    for t in trades:
        k = int((t["ts"] - start) // BIN_S)
        if 0 <= k < NBINS:
            b = bins[k]
            b["tx"] += 1
            b["vol"] += t["usd"]
            b["buys" if t["side"] == "buy" else "sells"] += 1
            if t["price"]:
                b["price"] = t["price"]          # close
    return bins


def base_peak(prices, times):
    """cleaned log path -> (i_base, i_peak) with base = lowest before peak."""
    idx = [i for i, p in enumerate(prices) if p]
    if len(idx) < 3:
        return None
    ip = max(idx, key=lambda i: prices[i])
    before = [i for i in idx if i <= ip]
    ib = min(before, key=lambda i: prices[i])
    return ib, ip


def level_windows(ys):
    """Rolling 4-bin medians. Returns (L_cur, L_ref, ref_start) where ref is the strongest earlier non-overlapping window."""
    n = len(ys)
    cur = statistics.median(ys[n - 4:])
    best, bi = None, None
    for s in range(0, n - 8 + 1):        # window [s, s+4) ends before the current window [n-4, n)
        m = statistics.median(ys[s:s + 4])
        if best is None or m > best:
            best, bi = m, s
    return cur, best, bi


def smooth_b(buys, sells):
    return (buys + 8) / (buys + sells + 16)


# ---------------- Channel A: Wake + Current Heat ----------------
def wake(obs, now, window_m=40):
    pts = [(o["obs_ts"], o["price_usd"]) for o in obs if o["price_usd"] and o["obs_ts"] >= now - window_m * 60]
    if len(pts) < 5:
        return unresolved("too few price observations yet", f"{len(pts)} observations in {window_m}m (need >= 5)")
    ts = [(t - pts[0][0]) / 60.0 for t, _ in pts]
    zs = [math.log(p) for _, p in pts]
    slope = theil_sen(ts, zs)
    S = max(0.0, math.tanh(slope / 0.006))
    C = coherence(ts, zs)
    H = S * C
    T = ts[-1] - ts[0]
    d2 = sum((ts[i + 1] - ts[i]) ** 2 for i in range(len(ts) - 1))
    neff = 1 + T * T / d2 if d2 else 1
    R = (neff / (neff + 10)) * (T / (T + 20))
    return dict(status="OK", value=H, positive=(H >= 0.50 and R >= 0.16), slope=slope, S=S, C=C, H=H, R=R,
                n_obs=len(pts), span_m=T)


# ---------------- Continuation ----------------
G_SP = [(0, 0), (.0003, .05), (.001, .15), (.002, .30), (.004, .50), (.006, .65), (.010, .80), (.015, .90), (.025, 1)]


def continuation(bins, cleaned):
    last8 = [(b["t"], cleaned[i]) for i, b in enumerate(bins) if i >= NBINS - 8 and cleaned[i]]
    if len(last8) < 4:
        return unresolved("too few recent trades to judge", f"{len(last8)} priced bins in last 24m (need >= 4)")
    ts, zs = [t for t, _ in last8], [math.log(p) for _, p in last8]
    SP = theil_sen(ts, zs)
    CP = coherence(ts, zs)
    UP = ladder(max(0.0, SP), G_SP) * CP
    yT = [math.log1p(b["tx"]) for b in bins]
    yV = [math.log1p(b["vol"]) for b in bins]
    curT, refT, iT = level_windows(yT)
    curV, refV, _ = level_windows(yV)
    if refT is None or refT <= 0:
        return unresolved("no earlier activity reference window")
    RT = min(1.0, math.exp(curT - refT))
    RV = min(1.0, math.exp(curV - refV)) if refV is not None else 0.0
    rhoT, rhoV = min(1.0, refT / 2), min(1.0, (refV or 0) / 3)
    UA = 0.65 * rhoT * RT + 0.35 * rhoV * RV
    cb = sum(b["buys"] for b in bins[-4:]), sum(b["sells"] for b in bins[-4:])
    rb = sum(b["buys"] for b in bins[iT:iT + 4]), sum(b["sells"] for b in bins[iT:iT + 4])
    Bc, Br = smooth_b(*cb), smooth_b(*rb)
    UB = max(0.0, math.tanh((Bc - 0.5) / 0.12)) * clip(1 + 1.5 * (Bc - Br))
    bp = base_peak(cleaned, [b["t"] for b in bins])
    if bp is None:
        return unresolved("not enough trades to find the move's base and peak")
    ib, ip = bp
    pc = next(p for p in reversed(cleaned) if p)
    rng = cleaned[ip] - cleaned[ib]
    Rhold = clip((pc - cleaned[ib]) / rng) if rng > 0 else 0.0     # no run -> nothing to continue
    GM = 0.0 if Rhold < 0.30 else ((Rhold - 0.30) / 0.10 if Rhold < 0.40 else 1.0)
    x2 = sorted([UP, UA, UB], reverse=True)[1]
    Cc = GM * x2
    return dict(status="OK", value=Cc, positive=Cc >= 0.30, S_P=SP, C_P=CP, U_P=UP, U_A=UA, U_B=UB, B_cur=Bc, B_ref=Br,
                R_hold=Rhold, G_M=GM)


# ---------------- Short-Term Fade ----------------
def short_term_fade(cleaned):
    prior = [(i, cleaned[i]) for i in range(28, 36) if cleaned[i]]
    now_ = [(i, cleaned[i]) for i in range(36, 40) if cleaned[i]]
    if len(prior) < 4 or len(now_) < 2:
        return unresolved("too few trades before or during the move", f"priced bins prior={len(prior)}/8 current={len(now_)}/4")
    sp = theil_sen([i for i, _ in prior], [math.log(p) for _, p in prior])
    sn = theil_sen([i for i, _ in now_], [math.log(p) for _, p in now_])
    if sp < 0.010:
        return dict(status="OK", value=None, positive=False, S_prior=sp, S_now=sn, note="the earlier move was too small to fade from", _detail="prior move not eligible (<0.010/bin)")
    F = 1.0 if sn < 0 else 1 - max(0.0, sn) / sp
    return dict(status="OK", value=F, positive=F >= 0.25, S_prior=sp, S_now=sn)


# ---------------- Extension ----------------
D_LAD = ext([(0, 0), (.10, .08), (.20, .18), (.50, .45), (.75, .62), (1.0, .75), (1.5, .88), (1.7, .91)])
D_LAD[-1] = (3.0, 1.0)


def extension(bins, cleaned):
    bp = base_peak(cleaned, None)
    if bp is None:
        return unresolved("not enough trades to price the move")
    ib, ip = bp
    lp = [math.log(p) if p else None for p in cleaned]
    m = 0
    after = [i for i in range(ip + 1, NBINS) if cleaned[i]]
    if after and ip > ib:
        it = min(after, key=lambda i: cleaned[i])
        retr = (lp[ip] - lp[it]) / (lp[ip] - lp[ib])
        if retr >= 0.40 and any(cleaned[j] > cleaned[it] for j in after if j > it):
            ib, m = it, 1
            ip = max((j for j in after if j >= it), key=lambda j: cleaned[j])
    pc = next(p for p in reversed(cleaned) if p)
    D = max(0.0, math.log(pc / cleaned[ib]))
    Trise = max(0.0, (ip - ib) * 3.0)
    d = ladder(D, D_LAD)
    v = 1 / (1 + (Trise / 60) ** 1.5)
    cur, pre = bins[-4:], bins[-8:-4]
    Tc, Tp = sum(b["tx"] for b in cur), sum(b["tx"] for b in pre)
    if Tc + Tp < 6:
        q, s = 0.0, None
    else:
        Vc, Vp = sum(b["vol"] for b in cur), sum(b["vol"] for b in pre)
        Bc = smooth_b(sum(b["buys"] for b in cur), sum(b["sells"] for b in cur))
        Bp = smooth_b(sum(b["buys"] for b in pre), sum(b["sells"] for b in pre))
        t = math.tanh(math.log((Tc + .5) / (Tp + .5)) / 1.25)
        vs = math.tanh(clip(math.log((Vc + .5) / (Vp + .5)), -3, 3) / 1.3)
        b = 0.60 * math.tanh((Bc - .5) / .20) + 0.40 * math.tanh((Bc - Bp) / .30)
        s = 0.60 * b + 0.30 * t + 0.10 * vs
        q = max(0.0, -s)
    E = d ** 1.4 * v ** 0.7 * (1 + 0.5 * q) * (1 + 0.10 * m)
    return dict(status="OK", value=E, positive=E >= 0.15, D=D, d=d, T_rise_m=Trise, v=v, support=s, q=q, reset=m,
                base_price=cleaned[ib], price_now=pc)


# ---------------- Exhaustion ----------------
R_LAD = ext([(0, 0), (.03, 0), (.05, .03), (.10, .08), (.20, .18), (.30, .30), (.50, .48), (.75, .65), (1.0, .76), (1.5, .87), (2.5, .95)])
DT_LAD = [(0, 0), (.15, .03), (.47, .10), (.90, .22), (1.5, .40), (2.3, .64), (2.7, .75), (4.1, .92), (5.9, 1)]
DV_LAD = [(0, 0), (.17, .02), (1.1, .10), (2.4, .24), (4.0, .47), (5.3, .67), (6.1, .77), (7.5, .92), (9.0, 1)]
FT_LAD = [(0, 0), (.01, .08), (.02, .20), (.04, .42), (.06, .62), (.10, .88), (.13, 1)]
FV_LAD = [(0, 0), (.03, .08), (.06, .20), (.11, .42), (.17, .63), (.27, .88), (.33, 1)]
RB_LAD = [(0, 0), (.05, .04), (.10, .11), (.15, .19), (.20, .28), (.25, .38), (.30, .48), (.35, .58), (.40, .66),
          (.45, .74), (.50, .80), (.55, .85), (.60, .89), (1.0, 1.0)]


def exhaustion(bins, cleaned):
    bp = base_peak(cleaned, None)
    if bp is None:
        return unresolved("not enough trades to price the move")
    ib, ip = bp
    RP = math.log(cleaned[ip] / cleaned[ib])
    r = ladder(RP, R_LAD)
    yT = [math.log1p(b["tx"]) for b in bins]
    yV = [math.log1p(b["vol"]) for b in bins]
    curT, refT, iT = level_windows(yT)
    curV, refV, _ = level_windows(yV)
    if refT is None:
        return unresolved("no reference window")
    dT = ladder(max(0.0, refT - curT), DT_LAD)
    dV = ladder(max(0.0, refV - curV), DV_LAD)
    GT = theil_sen(list(range(8)), yT[-8:])
    GV = theil_sen(list(range(8)), yV[-8:])
    fT, fV = ladder(max(0.0, -GT), FT_LAD), ladder(max(0.0, -GV), FV_LAD)
    dd = clip(dT * (1 + 0.25 * dV))
    f = 0.60 * fT + 0.40 * fV
    I = clip(dd * (1 + 0.50 * f))
    Bc = smooth_b(sum(b["buys"] for b in bins[-4:]), sum(b["sells"] for b in bins[-4:]))
    Br = smooth_b(sum(b["buys"] for b in bins[iT:iT + 4]), sum(b["sells"] for b in bins[iT:iT + 4]))
    rB = ladder(max(0.0, Br - Bc), RB_LAD)
    pc = next(p for p in reversed(cleaned) if p)
    rng = cleaned[ip] - cleaned[ib]
    Pret = clip((pc - cleaned[ib]) / rng) if rng > 0 else 0.0
    dpi = Pret * I
    TP = (ip - ib) * 3.0
    meff = r * (TP / (TP + 45))
    E = clip(r * I * (1 + 0.5 * rB) * (1 + 0.5 * dpi) * (1 + 0.15 * meff))
    return dict(status="OK", value=E, positive=E >= 0.40, R_P=RP, r=r, I_decay=I, d_T=dT, d_V=dV, f=f, r_B=rB,
                P_ret=Pret, m_eff=meff)


# ---------------- Pace Ignition ----------------
U_LAD = ext([(.10, 0), (.20, .04), (.40, .10), (.60, .18), (.80, .27), (1.0, .36), (1.3, .48), (1.6, .58), (2.0, .70), (2.5, .82), (3.0, .90)])
A_LAD = ext([(.50, 0), (1.0, .03), (1.5, .07), (2.0, .12), (2.7, .20), (4.0, .35), (5.2, .50), (7.0, .75), (9.0, .90)])


def _lstsq(X, y):
    """Normal equations for small systems (Gaussian elimination)."""
    n = len(X[0])
    A = [[sum(X[k][i] * X[k][j] for k in range(len(X))) for j in range(n)] for i in range(n)]
    b = [sum(X[k][i] * y[k] for k in range(len(X))) for i in range(n)]
    for i in range(n):
        piv = max(range(i, n), key=lambda r: abs(A[r][i]))
        A[i], A[piv], b[i], b[piv] = A[piv], A[i], b[piv], b[i]
        for r in range(i + 1, n):
            f = A[r][i] / A[i][i]
            for c in range(i, n):
                A[r][c] -= f * A[i][c]
            b[r] -= f * b[i]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (b[i] - sum(A[i][c] * x[c] for c in range(i + 1, n))) / A[i][i]
    return x


def pace_ignition(bins, coverage_ok):
    if not coverage_ok:
        return unresolved("pool not tracked long enough yet", "epoch tracked < 120m")
    xs = [b["tx"] for b in bins]
    y = [math.log1p(x) for x in xs]
    ts = [-1 + 2 * (k + 0.5) / NBINS for k in range(NBINS)]
    a, b_, c = _lstsq([[1, t, t * t] for t in ts], y)
    al, bl = _lstsq([[1, t] for t in ts], y)
    Lq = sum((y[k] - (a + b_ * ts[k] + c * ts[k] ** 2)) ** 2 for k in range(NBINS))
    Ll = sum((y[k] - (al + bl * ts[k])) ** 2 for k in range(NBINS))
    U = max(0.0, b_ + 2 * c)
    A = max(0.0, 4 * c)
    Q = clip((Ll - Lq) / (Ll + EPS))
    XR = statistics.median(xs[32:40])
    M = 1 - math.exp(-XR / 8)
    u, aa = ladder(U, U_LAD), ladder(A, A_LAD)
    P = clip(M * u ** 1.3 * (1 + 0.6 * aa ** 1.2) * (1 + 0.8 * Q))
    return dict(status="OK", value=P, positive=P >= 0.40, U=U, A=A, Q=Q, X_R=XR, M=M, u=u, a=aa)


# ---------------- Buy Juice ----------------
def buy_juice(trades, M, L, now):
    if not M or M <= 0:
        return unresolved("market cap unavailable")
    if not L or L <= 0:
        return unresolved("liquidity unavailable")
    tr = trades[-300:]
    if len(tr) < 61:
        return unresolved("too few trades to measure buying pressure", f"{len(tr)} canonical trades (need > 60 for two blocks)")
    r = len(tr) % 60
    cuts = []
    i = 0
    full = len(tr) // 60
    for _ in range(full):
        cuts.append(tr[i:i + 60]); i += 60
    if r:
        cuts.append(tr[i:])
    K = len(cuts)
    blocks = []
    for k, blk in enumerate(cuts, 1):
        E = 1.0 if len(blk) == 60 else len(blk) / 60
        if now - blk[-1]["ts"] > 3600:
            E = 0.0
        B = sum(t["usd"] for t in blk if t["side"] == "buy")
        S = sum(t["usd"] for t in blk if t["side"] == "sell")
        Np = max(B - S, 0.0)
        SM, SL = 1 - math.exp(-(Np / M) / 0.00757), 1 - math.exp(-(Np / L) / 0.02478)
        Ssig = SM ** 0.60 * SL ** 0.40
        dt = blk[-1]["ts"] - blk[0]["ts"]
        I = (1 + dt / 194) ** -0.60
        X = Ssig * I
        Q = sig((X - 0.1264) / 0.1319)
        w = math.exp(-0.20 * (K - k))
        blocks.append(dict(E=E, B=B, S=S, X=X, Q=Q, w=w))
    live = [b for b in blocks if b["E"] > 0]
    if len(live) < 2:
        return unresolved("not enough recent trading to measure buying pressure", "fewer than two non-stale blocks")
    Bt, St = sum(b["B"] for b in live), sum(b["S"] for b in live)
    Np = max(Bt - St, 0.0)
    D = max((Bt - St) / (Bt + St + EPS), 0.0)
    gD = sig(25 * (D - 0.06))
    SM, SL = 1 - math.exp(-(Np / M) / 0.00757), 1 - math.exp(-(Np / L) / 0.02478)
    S = SM ** 0.60 * SL ** 0.40
    gS = sig(25 * (S - 0.08))
    R = sum(b["w"] * b["E"] * b["Q"] for b in blocks) / (sum(b["w"] * b["E"] for b in blocks) + EPS)
    num = den = 0.0
    for a, b in zip(blocks, blocks[1:]):
        wt = math.sqrt(a["w"] * b["w"]) * math.sqrt(a["E"] * b["E"])
        num += wt * math.sqrt(a["Q"] * b["Q"])
        den += wt
    C = num / den if den else 0.0
    new, old = blocks[-2:], blocks[:-2]
    mu_new = statistics.mean(b["X"] for b in new)
    mu_old = statistics.mean(b["X"] for b in old) if old else mu_new
    rho = (mu_new + EPS) / (mu_old + EPS)
    Hm = min(1.5, rho ** 1.5 if rho < 1 else 1 + 0.35 * (1 - math.exp(-1.2 * (rho - 1))))
    P = min(1.0, R ** 0.40 * C ** 0.40 * Hm ** 0.20)
    gP = sig(15 * (P - 0.327))
    F = (1.0 * blocks[-1]["X"] + 0.6 * blocks[-2]["X"]) / 1.6
    A = sig((F - 0.1264) / 0.1500)
    gA = sig(15 * (A - 0.301))
    raw = (S ** 0.35) * (P ** 0.30) * (D ** 0.15) * (A ** 0.20)
    BJ = raw * gS * gP * gA * gD
    return dict(status="OK", value=BJ, positive=None, S=S, P=P, D=D, A=A, R=R, C=C, rho=rho, blocks=K,
                trades=len(tr), note="informational (no pass/fail)")


# ---------------- Liquidity Deep Check ----------------
def liquidity_deep(M, L, v30, lp_events, now):
    if not M or M <= 0:
        return unresolved("market cap unavailable")
    if not L or L <= 0:
        return unresolved("liquidity unavailable")
    QM = 1 - math.exp(-(L / M) / 0.3196)
    QV = 1.0 if v30 <= 0 else 1 - math.exp(-(L / v30) / 600.30)
    r = {}
    for m in (5, 15, 30):
        added = sum(e["usd_value"] or 0 for e in lp_events if e["kind"] == "mint" and e["block_ts"] >= now - m * 60)
        removed = sum(e["usd_value"] or 0 for e in lp_events if e["kind"] == "burn" and e["block_ts"] >= now - m * 60)
        N = max(0.0, removed - added)
        r[m] = L / (L + N)
    SL = r[5] ** 0.20 * r[15] ** 0.30 * r[30] ** 0.50
    LD = QM ** 0.30 * QV ** 0.30 * SL ** 0.40
    return dict(status="OK", value=LD, positive=None, Q_M=QM, Q_V=QV, S_L=SL, L=L, M=M, V30m=v30, note="informational (no pass/fail)")


# ---------------- orchestration ----------------
def compute(conn, ep, now, M, extra_pools=()):
    """All readings for one epoch. ep = pool_epochs row (dict) = the main pool (liquidity, observations, LP events).
    extra_pools: the token's other read pools (>= 5% of 24h volume, backfilled); their swaps are merged with the main
    pool's into one USD trade stream: the union of each pool's canonical trades (one per tx per pool)."""
    since = now - NBINS * BIN_S
    xp = [p for p in extra_pools if p != ep["pool"]]
    where = "(epoch_id=?" + (" OR pool IN (%s)" % ",".join("?" * len(xp)) if xp else "") + ")"
    cols = "block, block_ts, tx_hash, log_index, pool, side, token_amount, usd_value, exec_price_usd, origin"
    sw = [dict(r) for r in conn.execute(
        f"SELECT {cols} FROM swaps WHERE {where} AND block_ts >= ? ORDER BY block, log_index",
        (ep["epoch_id"], *xp, since - 3600))]
    trades_all = canonical_trades(sw)
    trades = [t for t in trades_all if t["ts"] >= since]
    main_all = canonical_trades([s for s in sw if s["pool"] == ep["pool"]])
    bt = [dict(r) for r in conn.execute(
        f"SELECT {cols} FROM swaps WHERE {where} ORDER BY block DESC, log_index DESC LIMIT 1500", (ep["epoch_id"], *xp))][::-1]
    bj_trades = canonical_trades(bt)
    obs = [dict(r) for r in conn.execute("SELECT obs_ts, price_usd, liq_usd FROM price_obs WHERE epoch_id=? AND obs_ts >= ? ORDER BY obs_ts",
                                         (ep["epoch_id"], now - 3 * 3600))]
    L = next((o["liq_usd"] for o in reversed(obs) if o["liq_usd"]), None)
    backfill = 7200 if (ep["source"] or "").startswith("pot") else 3600     # step-1 epochs backfilled 1h
    tracked_from = ep["start_ts"] - backfill
    coverage_ok = tracked_from <= since
    bins = make_bins(trades, now)
    cleaned = hampel([b["price"] for b in bins])
    priced = sum(1 for p in cleaned if p)
    out = {"_meta": dict(trades_120m=len(trades), trades_120m_main=sum(1 for t in main_all if t["ts"] >= since),
                         pools_read=1 + len(xp), priced_bins=priced, coverage_ok=coverage_ok, L=L, M=M,
                         obs_40m=sum(1 for o in obs if o["obs_ts"] >= now - 2400))}
    out["wake"] = wake(obs, now)
    out["current_heat"] = {k: out["wake"].get(k) for k in ("status", "value", "S", "C", "R", "why")}
    out["current_heat"]["positive"] = None                     # Current Heat makes no pass/fail decision
    if not coverage_ok:
        for k in ("continuation", "short_term_fade", "extension", "exhaustion"):
            out[k] = unresolved("pool not tracked long enough yet", "epoch tracked < 120m")
    elif priced < 12:
        for k in ("continuation", "short_term_fade", "extension", "exhaustion"):
            out[k] = unresolved("too few trades in the reading window", f"only {priced}/40 bins have trades (price)")
    else:
        out["continuation"] = continuation(bins, cleaned)
        out["short_term_fade"] = short_term_fade(cleaned)
        out["extension"] = extension(bins, cleaned)
        out["exhaustion"] = exhaustion(bins, cleaned)
    out["pace_ignition"] = pace_ignition(bins, coverage_ok)
    out["buy_juice"] = buy_juice(bj_trades, M, L, now)
    lp = [dict(r) for r in conn.execute("SELECT kind, usd_value, block_ts FROM lp_events WHERE epoch_id=? AND block_ts >= ?",
                                        (ep["epoch_id"], now - 1800))]
    v30 = sum(t["usd"] for t in main_all if t["ts"] >= now - 1800)       # Liquidity Deep Check: main pool's own flow vs its depth
    out["liquidity_deep_check"] = liquidity_deep(M, L, v30, lp, now)
    return out
