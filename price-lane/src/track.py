"""SPEC section 9: episodes, honest scoring, track record. Also the append-only out/episodes.jsonl.

Rules kept here:
- One row per EPISODE (from a published verdict change until the next one), never per 15-min tick.
- Score rows are INSERT-only (one per episode per horizon). Never rescored or edited; corrections would be new rows.
- episodes.jsonl is append-only: one row per published verdict change (sha256 of its inputs) and one row per refresh
  (sha256 of the verdicts.json bytes). Nothing here posts to HCS.
"""
import hashlib, json, os, random, statistics
from store import HOUR, DAY

SIDE = {"BUY_ZONE": 1, "SHORT_ZONE": -1, "AVOID": -1, "EXTENDED": -1, "EXTENDED_DOWN": 1}
HORIZONS = {"24h": DAY, "7d": 7 * DAY}


def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS episodes(id TEXT PRIMARY KEY, coin TEXT, label TEXT, prev_label TEXT, side INTEGER,
        tier TEXT, published_ms INTEGER, ref_mid REAL, atrd REAL, t1 REAL, inv REAL, inputs_sha256 TEXT,
        rand_24h REAL, rand_7d REAL, note TEXT);
    CREATE TABLE IF NOT EXISTS episode_inputs(id TEXT PRIMARY KEY, inputs TEXT);
    CREATE TABLE IF NOT EXISTS episode_corrections(episode_id TEXT, ts TEXT, reason TEXT, recaptured_inputs_sha256 TEXT,
        recaptured_inputs TEXT);
    CREATE TABLE IF NOT EXISTS scores(episode_id TEXT, horizon TEXT, scored_ms INTEGER, r REAL, ret_long REAL,
        hit INTEGER, outcome TEXT, mfe_atr REAL, mae_atr REAL, baseline_random REAL, PRIMARY KEY(episode_id, horizon));
    """)


def sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def append_jsonl(path, row):
    with open(path, "a") as f:
        f.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
        f.flush()
        os.fsync(f.fileno())


def hourly(c, coin, start, end):
    return c.execute("SELECT t,o,h,l,c FROM bars WHERE coin=? AND iv='1h' AND t>=? AND t<? ORDER BY t",
                     (coin, start, end)).fetchall()


def random_baseline(c, coin, side, publish_ms, h_ms, days):
    """Average side-adjusted return over horizon h from every hourly timestamp in the trailing `days` (entry and exit
    both before publish): the 'random entry' baseline."""
    rows = hourly(c, coin, publish_ms - days * DAY - HOUR, publish_ms)
    close = {t + HOUR: cl for t, _, _, _, cl in rows if t + HOUR <= publish_ms}  # price at the END of each closed hour
    rs = [side * (close[t + h_ms] / p - 1) for t, p in close.items()
          if t >= publish_ms - days * DAY and t + h_ms in close]
    return (sum(rs) / len(rs), len(rs)) if rs else (None, 0)


def open_episode(c, coin, label, prev_label, tier, publish_ms, ref_mid, X, action, inputs, note, jsonl_path,
                 confirmed_by, reason, days):
    side = SIDE.get(label, 0)
    eid = f"hl-price-{coin}-{publish_ms // 1000}"
    h = sha(inputs)
    t1 = inv = None
    if label in ("BUY_ZONE", "SHORT_ZONE") and action:
        t1, inv = action["targets"][0], action["invalidation"]
    r24 = r7 = None
    if side:
        r24, _ = random_baseline(c, coin, side, publish_ms, DAY, days)
        r7, _ = random_baseline(c, coin, side, publish_ms, 7 * DAY, days)
    c.execute("INSERT OR IGNORE INTO episodes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (eid, coin, label, prev_label, side, tier, publish_ms, ref_mid, X.get("atrd"), t1, inv, h, r24, r7, note))
    c.execute("INSERT OR IGNORE INTO episode_inputs VALUES(?,?)", (eid, json.dumps(inputs, sort_keys=True, default=str)))
    append_jsonl(jsonl_path, {"type": "verdict_change", "lane": "price", "chain": "hyperliquid", "episode_id": eid,
                              "asset": coin, "label": label, "prev_label": prev_label, "tier": tier,
                              "published_at": inputs["published_at"], "confirmed_by": confirmed_by,
                              "ref_mid": ref_mid, "reason": reason, "action": action, "scored_side": side,
                              "inputs_sha256": h, "note": note})
    return eid


def px_at(c, coin, ts):
    """Price at time ts = open of the first 1h bar starting at or after ts."""
    r = c.execute("SELECT o FROM bars WHERE coin=? AND iv='1h' AND t>=? ORDER BY t LIMIT 1", (coin, ts)).fetchone()
    return r[0] if r else None


def score_due(c, now):
    """Insert score rows for every episode whose horizon has passed and whose 1h bars cover it. Insert-only."""
    n = 0
    for eid, coin, label, side, pub, ref, atrd, t1, inv, r24, r7 in c.execute(
            "SELECT id, coin, label, side, published_ms, ref_mid, atrd, t1, inv, rand_24h, rand_7d FROM episodes "
            "WHERE side != 0").fetchall():
        for hz, h_ms in HORIZONS.items():
            if now < pub + h_ms or c.execute("SELECT 1 FROM scores WHERE episode_id=? AND horizon=?", (eid, hz)).fetchone():
                continue
            end = pub + h_ms
            p_end = px_at(c, coin, end)
            last = c.execute("SELECT MAX(t) FROM bars WHERE coin=? AND iv='1h'", (coin,)).fetchone()[0]
            if p_end is None or last is None or last + HOUR <= end:
                continue  # bars not there yet: try again next refresh
            first = -(-pub // HOUR) * HOUR  # bars that start after publish (no pre-publish range)
            bars = hourly(c, coin, first, end)
            ret_long = p_end / ref - 1
            r = side * ret_long
            outcome = None
            if t1 is not None and inv is not None:
                outcome = "OPEN"
                for _, _, hi, lo, _ in bars:
                    hit_t1 = hi >= t1 if side > 0 else lo <= t1
                    hit_inv = lo <= inv if side > 0 else hi >= inv
                    if hit_inv:  # same bar touching both counts as LOSS (conservative)
                        outcome = "LOSS"
                        break
                    if hit_t1:
                        outcome = "WIN"
                        break
            mfe = mae = None
            if bars and atrd:
                hh, ll = max(b[2] for b in bars), min(b[3] for b in bars)
                mfe, mae = ((hh - ref) / atrd, (ref - ll) / atrd) if side > 0 else ((ref - ll) / atrd, (hh - ref) / atrd)
            c.execute("INSERT INTO scores VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (eid, hz, now, r, ret_long, int(r > 0), outcome, mfe, mae, r24 if hz == "24h" else r7))
            n += 1
    return n


def bootstrap_ci(rows, iters=2000, seed=7):
    """90% interval of mean(r - random baseline), resampling whole publish DAYS (block bootstrap)."""
    by_day = {}
    for day, x in rows:
        by_day.setdefault(day, []).append(x)
    days = list(by_day)
    if len(days) < 2:
        return None, f"needs >= 2 distinct days (have {len(days)})"
    rng = random.Random(seed)
    means = []
    for _ in range(iters):
        xs = [x for d in (rng.choice(days) for _ in days) for x in by_day[d]]
        means.append(sum(xs) / len(xs))
    means.sort()
    return [round(means[int(0.05 * iters)], 6), round(means[int(0.95 * iters) - 1], 6)], "day-block bootstrap, 2000 resamples"


def track_record(c, ts):
    rows = c.execute("""SELECT e.label, e.tier, e.published_ms, s.horizon, s.r, s.ret_long, s.hit, s.outcome, s.mfe_atr,
                               s.mae_atr, s.baseline_random FROM scores s JOIN episodes e ON e.id = s.episode_id""").fetchall()
    n_ep = c.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
    n_scorable = c.execute("SELECT COUNT(*) FROM episodes WHERE side != 0").fetchone()[0]
    n_corr = c.execute("SELECT COUNT(*) FROM episode_corrections").fetchone()[0]
    groups = {}
    for lab, tier, pub, hz, *rest in rows:
        for key in ((lab, "ALL", hz), (lab, tier, hz)):
            groups.setdefault(key, []).append((pub, *rest))
    stats = []
    for (lab, tier, hz), g in sorted(groups.items()):
        rs = [x[1] for x in g]
        edge = [(x[0] // DAY, x[1] - x[7]) for x in g if x[7] is not None]
        ci, ci_note = bootstrap_ci(edge)
        outs = [x[4] for x in g if x[4]]
        mf = [x[5] for x in g if x[5] is not None]
        ma = [x[6] for x in g if x[6] is not None]
        stats.append({
            "verdict": lab, "tier": tier, "horizon": hz, "n": len(g),
            "hit_rate": round(sum(x[3] for x in g) / len(g), 4),
            "path": {k: outs.count(k) for k in ("WIN", "LOSS", "OPEN")} if outs else "n/a (not a trade verdict)",
            "mean_r": round(sum(rs) / len(rs), 6), "median_r": round(statistics.median(rs), 6),
            "mean_mfe_atr": round(sum(mf) / len(mf), 4) if mf else None,
            "mean_mae_atr": round(sum(ma) / len(ma), 4) if ma else None,
            "baselines": {"do_nothing": 0.0,
                          "random_entry_mean_r": round(sum(x[7] for x in g if x[7] is not None) / max(1, len(edge)), 6)
                          if edge else None,
                          "buy_and_hold_mean_r": round(sum(x[2] for x in g) / len(g), 6)},
            "edge_vs_random": round(sum(e for _, e in edge) / len(edge), 6) if edge else None,
            "edge_ci90": ci, "ci_method": ci_note})
    return {"generated_at": ts, "lane": "price", "chain": "hyperliquid",
            "episodes_total": n_ep, "episodes_scored_types": n_scorable, "score_rows": len(rows),
            "corrections": n_corr,
            "method": {"scored_verdicts": "BUY_ZONE (+1), SHORT_ZONE (-1), AVOID and EXTENDED as 'no long' (-1), "
                                          "EXTENDED_DOWN as 'no short' (+1); WAIT/NO_DATA not scored",
                       "r": "side x (price at publish + horizon / ref mid at publish - 1); price at t = open of the first 1h bar at or after t",
                       "path": "BUY/SHORT only, 1h bars after publish: t1 before invalidation = WIN, invalidation first (or same bar) = LOSS, neither = OPEN",
                       "mfe_mae": "max favourable / adverse excursion from ref, in ATRd at publish",
                       "random_entry": "same coin, same side, mean r over the same horizon from every hourly timestamp in the 90 days before publish",
                       "buy_and_hold": "long return over the same window",
                       "counting": "once per episode (publish until the verdict changes), never per 15-min tick",
                       "immutability": "score rows are insert-only; corrections would be new rows"},
            "stats": stats}
