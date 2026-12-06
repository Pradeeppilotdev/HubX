"""ROTATION TEST (one-off backtest, read-only): quick meme rotations on the stored ETH swaps.

Entry: every published HOT call (verdict_history, label turned HOT) at the call's mid (price_at_call). A new HOT call on a
token is skipped while that combo's previous trade on it is still held.
Exit: the FIRST of take-profit (+3/+5/+8%), stop (-3/-5%) or max hold (10/20/30 min), checked on the main pool's
fee-adjusted trade prices (same price path as the track record). A take-profit or stop exits at the price of the trade
that crossed it (gaps are not filled at the level); a time exit uses the last price at the hold limit.
Costs (real, at the time of each entry and exit, $100 and $500):
  - pool fee: v2 0.3%, v3 / PancakeSwap v3 the pool's fee tier, v4 the pool's live lpFee read at that block
  - price impact: from the pool's state at the block just before the trade (archive eth_call): v2 reserves (exact
    constant product), v3/v4 slot0 + active liquidity (exact while the trade stays inside the current tick range;
    trades that move the price by more than one tick spacing are counted as "impact is a lower bound")
  - token buy/sell tax from GoPlus (security_cache)
  - gas: block base fee + median priority fee (eth_feeHistory) at the entry and exit blocks, times the median gasUsed of
    real single-swap router transactions on the same protocol (receipts), priced at the WETH mid at that time
Missing evidence leaves a trade unscored with the reason (never guessed): main pool changed, open swap gap, no pool
state, hooked v4 pool (hook fees unknown), no tax data, no gas data, still open.
Edge vs pot = net return - the average mid-to-mid move of all other pot tokens over the same hold (no costs on the pot).
"Clearly positive" (fixed before looking at results): at BOTH sizes, >= 30 scored trades, mean and median net return
> 0, edge vs pot > 0, and the bootstrap lower bound of the mean net return (one-sided, 0.05/18 level for the 18 combos)
> 0. Only then is a suggested rotation written (the HOT action note reads it).
Run: python3 rotation.py  (writes out/rotation_test.json and out/ROTATION_TEST.md; logs/rotation.log has the numbers)."""
import bisect, json, logging, os, random, statistics, sys, time
from common import ROOT, LOGS, DB_PATH, BUDGETS, Budget, rpc
from chain import word, SEL, MULTICALL3, _enc_agg3, _dec_agg3
from keccak import k
import trackrecord, v4

OUT = os.path.join(ROOT, "out")
TPS, SLS, HOLDS = (0.03, 0.05, 0.08), (0.03, 0.05), (600, 1200, 1800)
SIZES = (100, 500)
MIN_N = 30
ALPHA = 0.05 / (len(TPS) * len(SLS) * len(HOLDS))
SPACING = {100: 1, 500: 10, 2500: 50, 3000: 60, 10000: 200}
ROUTERS = {"0x66a9893cc07d91d95644aedd05d03f95e1dba8af", "0x3fc91a3afd70395cd496c647d5a6cc9d4b2b7fad",
           "0xef1c6e67703c7bd7107eed8303fbe6ec2554bf6b", "0x7a250d5630b4cf539739df2c5dacb4c659f2488d",
           "0x68b3465833fb72a70ecdf485e0e4c7bd8665fc45", "0xe592427a0aece92de3edee1f18e0157c05861564",
           "0x13f4ea83d0bd40e75c8222255bc855a974568dd4", "0x1b81d678ffb9c0263b24a97847620c99d213eb14",
           "0x65b382653f7c31bc0af67f188122035461ec9c76"}
SWAP_TOPICS = {k("Swap(address,uint256,uint256,uint256,uint256,address)"),                       # v2
               k("Swap(address,address,int256,int256,uint160,uint128,int24)"),                    # v3
               k("Swap(address,address,int256,int256,uint160,uint128,int24,uint128,uint128)"),    # pancake v3
               v4.T_SWAP}
WETHS = ("WETH", "ETH")

log = logging.getLogger("rotation")
for n, r_ in (("rpc:tenderly", 1.0), ("rpc:blockpi", 0.7), ("rpc:drpc", 0.5), ("rpc:publicnode", 1.0)):
    BUDGETS[n] = Budget(r_, 2)                       # stay gentle next to the live app
ARCH = [["tenderly", "blockpi", "drpc"], ["blockpi", "tenderly", "drpc"], ["drpc", "tenderly", "blockpi"]]
_rot = [0]


def _order(head=False):
    _rot[0] += 1
    o = ARCH[_rot[0] % len(ARCH)]
    return (["publicnode"] + o) if head and _rot[0] % 2 else o


def _mc(calls, blk):
    res, _ = rpc("eth_call", [{"to": MULTICALL3, "data": _enc_agg3(calls)}, hex(blk)], order=_order())
    return _dec_agg3(res)


def _db():
    import sqlite3
    c = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=60)
    c.row_factory = sqlite3.Row
    return c


class Ctx:
    def __init__(self, conn):
        self.d = trackrecord.Data(conn)
        self.ep = {r["epoch_id"]: dict(r) for r in conn.execute(
            """SELECT e.epoch_id, e.token, e.pool, e.protocol, e.token_is0, e.quote_symbol, e.token_decimals,
                      e.quote_decimals, v.fee_tier FROM pool_epochs e LEFT JOIN venue_pools v ON v.pool = e.pool""")}
        self.v4meta = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT pool_id, tick_spacing, hooks FROM v4_pools")}
        self.qobs = {}            # epoch -> (ts, quote_usd)
        weth = []
        for eid, ts, pq, pu in conn.execute("SELECT epoch_id, obs_ts, price_quote, price_usd FROM price_obs "
                                           "WHERE price_quote > 0 AND price_usd > 0 ORDER BY obs_ts"):
            o = self.qobs.setdefault(eid, ([], []))
            o[0].append(ts)
            o[1].append(pu / pq)
            if self.ep.get(eid, {}).get("quote_symbol") in WETHS:
                weth.append((ts, pu / pq))
        self.weth_ts = [t for t, _ in weth]
        self.weth_px = [p for _, p in weth]
        bl = conn.execute("SELECT block_ts, MAX(block) FROM swaps WHERE block_ts IS NOT NULL GROUP BY block_ts ORDER BY block_ts").fetchall()
        self.blk_ts = [r[0] for r in bl]
        self.blk = [r[1] for r in bl]
        self.tax = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT token, buy_tax, sell_tax FROM security_cache")}
        self.state_cache, self.gas = {}, {}
        self.gas_units = {}

    def block_at(self, t):
        i = bisect.bisect_right(self.blk_ts, t) - 1
        return self.blk[i] if i >= 0 and t - self.blk_ts[i] <= 120 else None

    def weth_usd(self, t):
        i = bisect.bisect_right(self.weth_ts, t) - 1
        return self.weth_px[i] if i >= 0 and t - self.weth_ts[i] <= 900 else None

    def quote_usd(self, eid, t):
        ts, px = self.qobs.get(eid, ((), ()))
        i = bisect.bisect_right(ts, t) - 1
        return px[i] if i >= 0 and t - ts[i] <= 900 else None


# ---------- chain evidence ----------
def fee_history(ctx, b0, b1):
    """{block: base+median priority fee (wei)} for [b0, b1]."""
    cur = b1
    while cur >= b0:
        n = min(1024, cur - b0 + 1)
        try:
            res, _ = rpc("eth_feeHistory", [hex(n), hex(cur), [50]], order=_order())
        except Exception as e:
            log.warning("feeHistory up to %d failed: %s", cur, str(e)[:150])
            cur -= n
            continue
        first = int(res["oldestBlock"], 16)
        for i, bf in enumerate(res["baseFeePerGas"][:n]):
            pr = res.get("reward", [])[i][0] if i < len(res.get("reward", [])) else "0x0"
            ctx.gas[first + i] = int(bf, 16) + int(pr, 16)
        cur = first - 1
    log.info("fee history: %d blocks", len(ctx.gas))


def gas_units(ctx, conn):
    """Median gasUsed of real router transactions with exactly one swap log, per protocol."""
    for proto in ("v2", "v3", "pcs_v3", "v4"):
        q = ",".join("?" * len(ROUTERS))                # swaps whose caller is a known router (sender field)
        hs = [r[0] for r in conn.execute(f"SELECT DISTINCT tx_hash FROM swaps WHERE protocol=? AND lower(sender) IN ({q}) "
                                         "ORDER BY block DESC LIMIT 200", (proto, *ROUTERS))]
        got, tried = [], 0
        for h in hs:
            if len(got) >= 25 or tried >= 80:
                break
            tried += 1
            try:
                r, _ = rpc("eth_getTransactionReceipt", [h], order=_order(head=True))
            except Exception:
                continue
            if not r or (r.get("to") or "").lower() not in ROUTERS:
                continue
            if sum(1 for lg in r["logs"] if lg["topics"] and lg["topics"][0] in SWAP_TOPICS) != 1:
                continue
            got.append(int(r["gasUsed"], 16))
        ctx.gas_units[proto] = statistics.median(got) if len(got) >= 5 else None
        log.info("gas units %s: median %s from %d router single-swap receipts (%d tried)", proto, ctx.gas_units[proto], len(got), tried)


def pool_state(ctx, eid, blk):
    """State at the END of block blk: dict(kind, ...) or None (with reason string)."""
    key = (eid, blk)
    if key in ctx.state_cache:
        return ctx.state_cache[key]
    e = ctx.ep[eid]
    out = None
    try:
        if e["protocol"] == "v4":
            ts_, hooks = ctx.v4meta.get(e["pool"], (None, None))
            if hooks is None:
                out = "v4 pool metadata missing"
            elif v4.is_hooked(hooks):
                out = "hooked v4 pool (hook fees unknown)"
            else:
                pid = e["pool"]
                (ok0, d0), (ok1, d1) = _mc([(v4.STATE_VIEW, v4.S_SLOT0 + pid[2:]), (v4.STATE_VIEW, v4.S_LIQ + pid[2:])], blk)
                if ok0 and ok1 and len(d0) >= 2 + 64 * 4 and word(d0, 0) and word(d1, 0):
                    out = dict(kind="cl", sqrtP=word(d0, 0) / 2 ** 96, L=word(d1, 0), fee=word(d0, 3) / 1e6, spacing=ts_)
                else:
                    out = "no v4 state at that block"
        elif e["protocol"] == "v2":
            (ok, d), = _mc([(e["pool"], SEL["getReserves"])], blk)
            if ok and len(d) >= 130:
                r0, r1 = word(d, 0), word(d, 1)
                rt, rq = (r0, r1) if e["token_is0"] else (r1, r0)
                out = dict(kind="v2", rt=rt, rq=rq, fee=0.003) if rt and rq else "empty v2 reserves"
            else:
                out = "getReserves failed at that block"
        else:
            ft = e["fee_tier"]
            if not ft or ft not in SPACING:
                out = "fee tier unknown"
            else:
                (ok0, d0), (ok1, d1) = _mc([(e["pool"], SEL["slot0"]), (e["pool"], SEL["liquidity"])], blk)
                if ok0 and ok1 and len(d0) >= 130:
                    sp, L = word(d0, 0), word(d1, 0)
                    out = dict(kind="cl", sqrtP=sp / 2 ** 96, L=L, fee=ft / 1e6, spacing=SPACING[ft]) if sp and L else "no active liquidity"
                else:
                    out = "slot0/liquidity failed at that block"
    except Exception as ex:
        out = "pool state read failed: " + str(ex)[:80]
    ctx.state_cache[key] = out
    return out


def buy_ratio(st, a_raw, token_is0):
    """avg price paid / mid, for a_raw quote units in (after fee). Returns (ratio, lower_bound_flag)."""
    if st["kind"] == "v2":
        return 1 + a_raw / st["rq"], False
    s, L = st["sqrtP"], st["L"]
    r = 1 + (a_raw / (L * s) if token_is0 else a_raw * s / L)         # sqrtP'/sqrtP (token0) or sqrtP/sqrtP' (token1)
    return r, _ticks(r) > st["spacing"]


def sell_ratio(st, b_raw, token_is0):
    """proceeds / mid value, for b_raw token units in (after fee)."""
    if st["kind"] == "v2":
        return 1 / (1 + b_raw / st["rt"]), False
    s, L = st["sqrtP"], st["L"]
    x = b_raw * s / L if token_is0 else b_raw / (L * s)
    return 1 / (1 + x), _ticks(1 + x) > st["spacing"]


def _ticks(r):
    import math
    return 2 * math.log(r) / math.log(1.0001)         # price moves by r^2 for a sqrt-price move of r


# ---------- simulation ----------
def entries(conn, d):
    out = []
    for r in conn.execute("SELECT id, token, symbol, call_ts, price_at_call FROM verdict_history WHERE label='HOT' ORDER BY call_ts, id"):
        out.append(dict(r))
    return out


def path_exit(ctx, e, eid, end_ts, tp, sl, hold, now):
    """(exit_ts, exit_mid, reason, path) or (None, None, why, None)."""
    d = ctx.d
    t0, entry = e["call_ts"], e["price_at_call"]
    t1 = t0 + hold
    if now < t1 + 120:
        return None, None, "still open", None
    if end_ts is not None and end_ts < t1:
        return None, None, "main pool changed during the hold", None
    if eid in d.open_gaps:
        return None, None, "open swap gap on the main pool", None
    ts, px = d.trades.get(eid, ((), ()))
    a, b = bisect.bisect_right(ts, t0), bisect.bisect_right(ts, t1)
    for j in range(a, b):
        g = px[j] / entry - 1
        if g >= tp:
            return ts[j], px[j], "take-profit", px[a:j + 1]
        if g <= -sl:
            return ts[j], px[j], "stop", px[a:j + 1]
    last_t = ts[b - 1] if b > a else None
    ots, opx = d.obs.get(eid, ((), ()))
    k_ = bisect.bisect_right(ots, t1) - 1
    if k_ >= 0 and (last_t is None or ots[k_] > last_t) and ots[k_] >= t0 - 900:
        m = opx[k_]
    elif last_t is not None:
        m = px[b - 1]
    else:
        return None, None, "no price at the hold limit", None
    return t1, m, "max hold", px[a:b]


def costed(ctx, e, eid, xt, xm, size):
    """Net return at this size, or (None, why)."""
    ep = ctx.ep[eid]
    t0, entry = e["call_ts"], e["price_at_call"]
    tx = ctx.tax.get(e["token"])
    if not tx or tx[0] is None or tx[1] is None:
        return None, "no tax data", False
    bt, stx = tx
    b0, b1 = ctx.block_at(t0), ctx.block_at(xt)
    if b0 is None or b1 is None:
        return None, "no block for the entry/exit time", False
    s0, s1 = pool_state(ctx, eid, b0), pool_state(ctx, eid, b1)
    if isinstance(s0, str) or s0 is None:
        return None, s0 or "no pool state", False
    if isinstance(s1, str) or s1 is None:
        return None, s1 or "no pool state", False
    qu0, qu1 = ctx.quote_usd(eid, t0), ctx.quote_usd(eid, xt)
    w0, w1 = ctx.weth_usd(t0), ctx.weth_usd(xt)
    unit = ctx.gas_units.get(ep["protocol"])
    g0, g1 = ctx.gas.get(b0 + 1), ctx.gas.get(b1 + 1)
    if not (qu0 and qu1):
        return None, "no quote-asset price", False
    if not (unit and g0 and g1 and w0 and w1):
        return None, "no gas data", False
    gas_usd = unit * g0 * 1e-18 * w0 + unit * g1 * 1e-18 * w1
    f0, f1 = s0["fee"], s1["fee"]
    a_raw = size * (1 - f0) / qu0 * 10 ** ep["quote_decimals"]
    rb, lb0 = buy_ratio(s0, a_raw, ep["token_is0"])
    tokens = size * (1 - f0) * (1 - bt) / (entry * rb)
    b_raw = tokens * (1 - stx) * (1 - f1) * 10 ** ep["token_decimals"]
    rs, lb1 = sell_ratio(s1, b_raw, ep["token_is0"])
    proceeds = tokens * (1 - stx) * (1 - f1) * xm * rs
    return (proceeds - gas_usd) / size - 1, dict(fee=f0 + f1, impact=(rb - 1) + (1 - rs), gas_usd=gas_usd,
                                                 tax=bt + stx), lb0 or lb1


def boot_lb(xs, alpha=ALPHA, n=4000):
    rnd = random.Random(7)
    ms = sorted(sum(rnd.choice(xs) for _ in xs) / len(xs) for _ in range(n))
    return ms[max(0, int(alpha * n) - 1)]


def run(limit=None):
    t_start = time.time()
    conn = _db()
    ctx = Ctx(conn)
    now = int(time.time())
    es = entries(conn, ctx.d)[:limit] if limit else entries(conn, ctx.d)
    log.info("HOT calls: %d", len(es))
    gas_units(ctx, conn)
    blks = [b for b in (ctx.block_at(e["call_ts"]) for e in es) if b]
    if blks:
        fee_history(ctx, min(blks), max(ctx.blk) + 1)
    combos = [(tp, sl, h) for tp in TPS for sl in SLS for h in HOLDS]
    rows = []
    for ci, (tp, sl, h) in enumerate(combos):
        held = {}
        for e in es:
            tok = e["token"]
            if held.get(tok, 0) > e["call_ts"]:
                continue
            eid, end_ts = ctx.d.epoch_at(tok, e["call_ts"])
            base = dict(combo=f"tp{tp}_sl{sl}_h{h}", tp=tp, sl=sl, hold=h, id=e["id"], token=tok, symbol=e["symbol"],
                        entry_ts=e["call_ts"])
            if not eid or not e["price_at_call"]:
                rows.append({**base, "status": "unscored", "why": "no main pool / mid at the call"})
                continue
            xt, xm, why, path = path_exit(ctx, e, eid, end_ts, tp, sl, h, now)
            if xt is None:
                held[tok] = e["call_ts"] + h
                rows.append({**base, "status": "open" if why == "still open" else "unscored", "why": why})
                continue
            held[tok] = xt
            gross = xm / e["price_at_call"] - 1
            pb, nb = trackrecord._pot_avg(ctx.d, tok, e["call_ts"], xt)
            r = {**base, "status": "closed", "exit_ts": xt, "exit_reason": why, "hold_s": xt - e["call_ts"],
                 "gross": gross, "pot": pb, "npot": nb}
            for s in SIZES:
                net, info, lb = costed(ctx, e, eid, xt, xm, s)
                r[f"net_{s}"] = net
                r[f"cost_{s}"] = info
                r[f"lb_{s}"] = lb
            rows.append(r)
        log.info("combo %d/%d %s done (%d pool states cached, %.0fs)", ci + 1, len(combos), combos[ci],
                 len(ctx.state_cache), time.time() - t_start)
    return summarize(ctx, rows, es, now, t_start)


def _pct(x):
    return None if x is None else round(x * 100, 2)


def summarize(ctx, rows, es, now, t_start):
    res, best = [], []
    for tp in TPS:
        for sl in SLS:
            for h in HOLDS:
                c = f"tp{tp}_sl{sl}_h{h}"
                rs = [r for r in rows if r["combo"] == c]
                cl = [r for r in rs if r["status"] == "closed"]
                ent = dict(take_profit_pct=round(tp * 100), stop_pct=round(sl * 100), max_hold_min=h // 60,
                           trades=len(cl), open=sum(r["status"] == "open" for r in rs),
                           unscored_before_costs=sum(r["status"] == "unscored" for r in rs),
                           exits={x: sum(r["exit_reason"] == x for r in cl) for x in ("take-profit", "stop", "max hold")},
                           gross_mean_pct=_pct(statistics.mean([r["gross"] for r in cl])) if cl else None,
                           sizes={})
                ok_all = True
                for s in SIZES:
                    sc = [r for r in cl if r[f"net_{s}"] is not None]
                    nets = [r[f"net_{s}"] for r in sc]
                    edges = [r[f"net_{s}"] - r["pot"] for r in sc if r["pot"] is not None]
                    why = {}
                    for r in cl:
                        if r[f"net_{s}"] is None:
                            why[r[f"cost_{s}"]] = why.get(r[f"cost_{s}"], 0) + 1
                    st = dict(trades=len(sc), unscored=why,
                              win_rate_pct=_pct(sum(x > 0 for x in nets) / len(nets)) if nets else None,
                              mean_net_pct=_pct(statistics.mean(nets)) if nets else None,
                              median_net_pct=_pct(statistics.median(nets)) if nets else None,
                              edge_vs_pot_pct=_pct(statistics.mean(edges)) if edges else None,
                              trades_with_pot=len(edges),
                              impact_lower_bound_trades=sum(1 for r in sc if r[f"lb_{s}"]),
                              avg_cost_pct=dict(
                                  pool_fee=_pct(statistics.mean([r[f"cost_{s}"]["fee"] for r in sc])) if sc else None,
                                  impact=_pct(statistics.mean([r[f"cost_{s}"]["impact"] for r in sc])) if sc else None,
                                  gas=_pct(statistics.mean([r[f"cost_{s}"]["gas_usd"] / s for r in sc])) if sc else None,
                                  tax=_pct(statistics.mean([r[f"cost_{s}"]["tax"] for r in sc])) if sc else None))
                    lb = boot_lb(nets) if len(nets) >= MIN_N else None
                    st["mean_net_lower_bound_pct"] = _pct(lb)
                    clear = (len(nets) >= MIN_N and statistics.mean(nets) > 0 and statistics.median(nets) > 0
                             and edges and statistics.mean(edges) > 0 and lb is not None and lb > 0)
                    st["clearly_positive"] = bool(clear)
                    ok_all = ok_all and clear
                    ent["sizes"][f"${s}"] = st
                ent["clearly_positive_both_sizes"] = ok_all
                if ok_all:
                    best.append(ent)
                res.append(ent)
    sug = None
    if best:
        b = max(best, key=lambda x: x["sizes"]["$100"]["mean_net_lower_bound_pct"])
        sug = dict(take_profit_pct=b["take_profit_pct"], stop_pct=b["stop_pct"], max_hold_min=b["max_hold_min"],
                   text=f"take +{b['take_profit_pct']}%, stop -{b['stop_pct']}%, out within {b['max_hold_min']} min")
    span = (min(e["call_ts"] for e in es), max(e["call_ts"] for e in es)) if es else (None, None)
    out = dict(generated=trackrecord.iso(now), runtime_s=round(time.time() - t_start), hot_calls=len(es),
               data_from=trackrecord.iso(span[0]) if span[0] else None, data_to=trackrecord.iso(span[1]) if span[1] else None,
               gas_units_median=ctx.gas_units, combos=res, suggested_rotation=sug,
               caveats=["About one day of data, in a falling market: one regime, small samples.",
                        "Picking the best of 18 combos x 2 sizes is fitting: the best row is biased upward. The "
                        "'clearly positive' bar (both sizes, mean and median net > 0, beats the pot, bootstrap lower "
                        "bound > 0 at a level corrected for 18 combos) was fixed before the run.",
                        "Exits fill at the price of the trade that crossed the level (no limit fills); entries at the "
                        "published call mid, so the time it takes to act is not modelled.",
                        "v3/v4 impact assumes the trade stays in the current tick range; trades that cross it are "
                        "counted per row as a lower bound."],
               method=__doc__)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "rotation_test.json.tmp"), "w") as f:
        json.dump(out, f, indent=1)
    os.replace(os.path.join(OUT, "rotation_test.json.tmp"), os.path.join(OUT, "rotation_test.json"))
    with open(os.path.join(LOGS, "rotation_trades.json"), "w") as f:
        json.dump(rows, f, default=str)
    write_md(out)
    return out


def write_md(o):
    L = [f"# Rotation test (HOT entries, TP / stop / max hold, net of costs)", "",
         f"Generated {o['generated']} · {o['hot_calls']} HOT calls from {o['data_from']} to {o['data_to']} · "
         f"runtime {o['runtime_s']} s", "",
         "**Caveats:** " + " ".join(o["caveats"]), "",
         "Gas units (median gasUsed, real router single-swap txs): " +
         ", ".join(f"{k_} {v}" for k_, v in o["gas_units_median"].items()), ""]
    for s in SIZES:
        L += [f"## ${s} per trade", "",
              "| TP | Stop | Hold | Trades | Win % | Mean net % | Median net % | Edge vs pot % | Mean LB % | TP/stop/time exits | Fee / impact / gas / tax % | Unscored | Clearly + |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for c in o["combos"]:
            x = c["sizes"][f"${s}"]
            a = x["avg_cost_pct"]
            L.append(f"| +{c['take_profit_pct']} | -{c['stop_pct']} | {c['max_hold_min']}m | {x['trades']} | {x['win_rate_pct']} | "
                     f"{x['mean_net_pct']} | {x['median_net_pct']} | {x['edge_vs_pot_pct']} | {x['mean_net_lower_bound_pct']} | "
                     f"{c['exits']['take-profit']}/{c['exits']['stop']}/{c['exits']['max hold']} | "
                     f"{a['pool_fee']} / {a['impact']} / {a['gas']} / {a['tax']} | "
                     f"{c['unscored_before_costs'] + sum(x['unscored'].values())} (+{c['open']} open) | {'YES' if x['clearly_positive'] else 'no'} |")
        L.append("")
    s = o["suggested_rotation"]
    L += ["## Result", "", (f"Clearly positive at both sizes: **{s['text']}** (now in the HOT action note)." if s else
                             "No combo is clearly positive after costs at both sizes: the HOT action note is unchanged."), ""]
    with open(os.path.join(OUT, "ROTATION_TEST.md"), "w") as f:
        f.write("\n".join(L))


def suggestion():
    """Suggested rotation text for the HOT note, or None (read from out/rotation_test.json)."""
    try:
        with open(os.path.join(OUT, "rotation_test.json")) as f:
            s = json.load(f).get("suggested_rotation")
        return s["text"] if s else None
    except Exception:
        return None


if __name__ == "__main__":
    os.makedirs(LOGS, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(os.path.join(LOGS, "rotation.log")), logging.StreamHandler()])
    lim = int(sys.argv[1]) if len(sys.argv) > 1 else None
    o = run(lim)
    log.info("done: suggested rotation = %s", o["suggested_rotation"])
    with open(os.path.join(OUT, "rotation_test.done"), "w") as f:
        f.write(o["generated"] + "\n")
