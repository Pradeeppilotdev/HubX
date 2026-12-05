#!/usr/bin/env node
// refresh.js — incremental updater for the HubX DeFi routes backfill.
//
// For each pool it fetches ONLY the Mirror Node events newer than the last
// stored report end (reports.last60Days.toUnixSecondsExclusive), decodes and
// prices them exactly the way the existing data was decoded and priced
// (build_backfill_v2.py / lib_backfill.py), appends them, drops events older
// than the rolling 60-day window, and rolls the 30/60-day reports forward.
// The JSON is rewritten atomically (tmp + rename).
//
// Read-only: it only GETs https://mainnet-public.mirrornode.hedera.com. No
// wallet, key, or transaction is ever used.
//
// Event layouts (verified against the stored events, which ARE the decode the
// engine trusts):
//   V1 swap topic 0xd78ad95f…  data=[a0In,a1In,a0Out,a1Out]   (4 words)
//   V1 mint topic 0x4c209b5f…  data=[+amt0,+amt1]             (2 words)
//   V1 burn topic 0xddcd412f…  data=[ amt0, amt1]             (2 words, negated)
//   V2 swap topic 0xc42079f9…  7 words; sign of amountN = pool change
//   V2 mint topic 0x7a53080b…  data=[posId,amount0,amount1]  deltaA=w[2] deltaB=w[3]
//   V2 burn topic 0x0c396cd9…  data=[posId,amount0,amount1]  deltaA=-w[1] deltaB=-w[2]
//
// Pricing mirrors build_backfill_v2.price_events:
//   - HBAR pools price the HBAR leg. Tier 1 = a historical HBAR candle the
//     backfill already carried, tier 2 = a fresh USDC/HBAR anchor close for the
//     same hour, tier 3 = carry-forward of the most recent known candle.
//   - USDC/USDT0 prices the USDC leg, anchored through HBAR/USDC (tier 2), with
//     the same tier-3 carry-forward. A degenerate swap with no USDC leg values
//     the USDT0 leg at the same anchor instead of emitting zero volume.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const MIRROR = 'https://mainnet-public.mirrornode.hedera.com';
const HBAR = '0.0.1456986';
const USDC = '0.0.456858';
const USDT0 = '0.0.10282787';
const USDC_HBAR_POOL = '0.0.3964804'; // price anchor for non-HBAR pools
const DAY = 86400;
const WINDOW_DAYS = 60;
const S96 = 2 ** 96; // 2**96, exact in float64

const TOPICS = {
  v1: {
    swap: '0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822',
    mint: '0x4c209b5fc8ad50758f13e2e1088ba56a560dff690a1c6fef26394f4c03821c4f',
    burn: '0xddcd412f0b1252819cb1fd330b93224ca42612892bb3f4f789976e6d81936496',
  },
  v2: {
    swap: '0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67',
    mint: '0x7a53080ba414158be7ec69b987b5fb7d07dee101fe85488f0853ae16239d0bde',
    burn: '0x0c396cd989a39f4459b5fa1aed6a9a8dcdbc45908acfd67e028cd568da98982c',
  },
};

// ---- args ----
function argValue(flag) { const i = process.argv.indexOf(flag); return i >= 0 ? process.argv[i + 1] : null; }
const here = path.dirname(fileURLToPath(import.meta.url));
function findInput(explicit) {
  if (explicit) { const p = path.resolve(explicit); if (fs.existsSync(p)) return p; throw new Error(`--input not found: ${explicit}`); }
  for (const name of ['market-backfill-v2.json', 'market-backfill.json']) {
    for (const base of [process.cwd(), here, path.join(here, 'input')]) {
      const c = path.join(base, name); if (fs.existsSync(c)) return c;
    }
  }
  throw new Error('No market-backfill-v2.json or market-backfill.json found');
}
const INPUT = findInput(argValue('--input'));
const VERIFY_CID = argValue('--verify');
const DRY_RUN = process.argv.includes('--dry-run');

const log = (...a) => console.log(new Date().toISOString(), ...a);

// ---- fetch with 429/5xx backoff ----
async function fetchJson(url, tries = 8) {
  let last;
  for (let attempt = 0; attempt < tries; attempt++) {
    try {
      const r = await fetch(url, { headers: { 'User-Agent': 'hubx-routes-refresh/1.0', accept: 'application/json' }, signal: AbortSignal.timeout(60000) });
      if (r.ok) return await r.json();
      if (r.status === 429 || r.status >= 500) {
        const ra = Number(r.headers.get('retry-after'));
        const wait = Number.isFinite(ra) && ra > 0 ? Math.min(60, ra) : Math.min(60, 2 ** attempt);
        log(`  ${r.status} on ${url.slice(0, 90)}… backoff ${wait}s (try ${attempt + 1}/${tries})`);
        last = new Error(`HTTP ${r.status}`);
        await new Promise(res => setTimeout(res, wait * 1000));
        continue;
      }
      throw new Error(`HTTP ${r.status} for ${url.slice(0, 90)}`);
    } catch (e) {
      last = e;
      if (/^HTTP 4\d\d/.test(String(e.message))) throw e; // not retryable
      log(`  net error on ${url.slice(0, 90)}… (${e.message}) backoff (try ${attempt + 1}/${tries})`);
      await new Promise(res => setTimeout(res, Math.min(30, 2 ** attempt) * 1000));
    }
  }
  throw last;
}
async function fetchLogs(contractId, start, end, topic0) {
  let url = `${MIRROR}/api/v1/contracts/${contractId}/results/logs?timestamp=gte:${Math.floor(start)}.000000000&timestamp=lt:${Math.floor(end)}.000000000&limit=100`;
  if (topic0) url += '&topic0=' + topic0;
  const logs = [];
  let pages = 0;
  while (url) {
    const d = await fetchJson(url);
    logs.push(...(d.logs || []));
    pages++;
    const nxt = d.links?.next;
    url = nxt ? MIRROR + nxt : null;
    if (pages > 5000) throw new Error(`too many pages (${pages}) for ${contractId}`);
    await new Promise(res => setTimeout(res, 40));
  }
  logs.sort((x, y) => Number(x.timestamp) - Number(y.timestamp) || x.index - y.index);
  return logs;
}

// ---- decode (matches lib_backfill.decode_log) ----
function words(str) {
  const s = str.startsWith('0x') ? str.slice(2) : str;
  const out = [];
  for (let i = 0; i + 64 <= s.length; i += 64) out.push(BigInt('0x' + s.slice(i, i + 64)));
  return out;
}
function signed(x) { return x >= (1n << 255n) ? x - (1n << 256n) : x; }
function decodeLog(raw, version, aId, bId) {
  const t0 = (raw.topics[0] || '').toLowerCase();
  const w = words(raw.data);
  const ts = raw.timestamp;
  const candle = (Number(ts.split('.')[0]) / 3600 | 0) * 3600;
  const common = { timestamp: ts, logIndex: raw.index, transactionHash: raw.transaction_hash };
  if (version === 'v1') {
    if (t0 === TOPICS.v1.swap && w.length >= 4) {
      const a0Net = w[0] - w[2]; // a0In - a0Out (pool A change)
      const a1Net = w[1] - w[3]; // a1In - a1Out (pool B change)
      let sold, bought;
      if (a0Net > 0n && a1Net < 0n) { sold = aId; bought = bId; }
      else if (a1Net > 0n && a0Net < 0n) { sold = bId; bought = aId; }
      else { sold = a0Net >= 0n ? aId : bId; bought = sold === aId ? bId : aId; }
      return { type: 'swap', ...common, deltaA: a0Net.toString(), deltaB: a1Net.toString(), soldTokenId: sold, boughtTokenId: bought, candleEndUnixSeconds: candle };
    }
    if (t0 === TOPICS.v1.mint && w.length >= 2) return { type: 'mint', ...common, deltaA: w[0].toString(), deltaB: w[1].toString() };
    if (t0 === TOPICS.v1.burn && w.length >= 2) return { type: 'burn', ...common, deltaA: (0n - w[0]).toString(), deltaB: (0n - w[1]).toString() };
    return null;
  }
  if (t0 === TOPICS.v2.swap && w.length >= 4) {
    const a0 = signed(w[0]);
    const a1 = signed(w[1]);
    let sold, bought;
    if (a0 > 0n && a1 < 0n) { sold = aId; bought = bId; }
    else if (a1 > 0n && a0 < 0n) { sold = bId; bought = aId; }
    else if (a0 === 0n && a1 > 0n) { sold = bId; bought = aId; }
    else if (a1 === 0n && a0 > 0n) { sold = aId; bought = bId; }
    else { sold = a0 >= 0n ? aId : bId; bought = sold === aId ? bId : aId; }
    return { type: 'swap', ...common, deltaA: a0.toString(), deltaB: a1.toString(), soldTokenId: sold, boughtTokenId: bought, candleEndUnixSeconds: candle };
  }
  if (t0 === TOPICS.v2.mint && w.length >= 4) return { type: 'mint', ...common, deltaA: w[2].toString(), deltaB: w[3].toString() };
  if (t0 === TOPICS.v2.burn && w.length >= 3) return { type: 'burn', ...common, deltaA: (0n - w[1]).toString(), deltaB: (0n - w[2]).toString() };
  return null;
}
// USDC/HBAR hourly closes from the anchor pool's swap sqrtPriceX96 (build_backfill_v2.extract_hbar_usdc_closes).
function extractCloses(rawSwapLogs) {
  const closes = {};
  for (const l of rawSwapLogs) {
    if ((l.topics[0] || '').toLowerCase() !== TOPICS.v2.swap) continue;
    const w = words(l.data);
    if (w.length < 3) continue;
    const sqrt = Number(w[2]);
    const p_raw = (sqrt / S96) ** 2;
    const hbar_per_usdc = p_raw * 1e-2;
    const usd_per_hbar = 1 / hbar_per_usdc;
    const candle = (Number(l.timestamp.split('.')[0]) / 3600 | 0) * 3600;
    closes[candle] = [hbar_per_usdc, usd_per_hbar]; // last swap in the hour wins
  }
  return closes;
}
// Most recent candle <= candle; if none, the earliest candle (carry_forward in lib_backfill).
function carryForward(candle, series) {
  if (candle in series) return series[candle];
  let prior = null;
  let minC = null;
  for (const c in series) {
    const cn = Number(c);
    if (cn <= candle && (prior === null || cn > prior)) prior = cn;
    if (minC === null || cn < minC) minC = cn;
  }
  if (prior !== null) return series[prior];
  return minC !== null ? series[minC] : undefined;
}
// Price new swaps exactly like build_backfill_v2.price_events.
//   hbarHist  = candle -> HBAR price carried by the backfill (tier 1)
//   usdcHist  = candle -> USDC price carried by the backfill (tier 2 base)
//   freshCloses = candle -> [hbarPerUsdc, usdPerHbar] from the anchor's new swaps (tier 2)
function priceEvents(events, pool, hbarHist, usdcHist, freshCloses) {
  const hasHbar = HBAR === pool.tokenA.id || HBAR === pool.tokenB.id;
  const hbarSeries = { ...hbarHist };
  for (const c in freshCloses) if (!(c in hbarHist)) hbarSeries[c] = freshCloses[c][1];
  const usdcSeries = { ...usdcHist };
  for (const [c, v] of Object.entries(freshCloses)) {
    const hbarPrice = (c in hbarHist) ? hbarHist[c] : v[1];
    usdcSeries[c] = hbarPrice * v[0];
  }
  const out = [];
  for (const e of events) {
    if (e.type !== 'swap') { out.push(e); continue; }
    const candle = e.candleEndUnixSeconds;
    let price, tier, tokenId, volumeUsd;
    if (hasHbar) {
      if (candle in hbarHist) { price = hbarHist[candle]; tier = 1; }
      else if (candle in freshCloses) { price = freshCloses[candle][1]; tier = 2; }
      else { price = carryForward(candle, hbarSeries); tier = 3; }
      tokenId = HBAR;
      const leg = (pool.tokenB.id === HBAR ? Math.abs(Number(e.deltaB)) : Math.abs(Number(e.deltaA)));
      volumeUsd = leg / 1e8 * price;
    } else {
      if (candle in usdcSeries) { price = usdcSeries[candle]; tier = 2; }
      else { price = carryForward(candle, usdcSeries); tier = 3; }
      tokenId = USDC;
      let leg = pool.tokenA.id === USDC ? Math.abs(Number(e.deltaA)) : Math.abs(Number(e.deltaB));
      if (leg === 0) { leg = pool.tokenA.id === USDC ? Math.abs(Number(e.deltaB)) : Math.abs(Number(e.deltaA)); tokenId = USDT0; }
      volumeUsd = leg / 1e6 * price;
    }
    if (price === undefined || !Number.isFinite(price)) { out.push({ ...e, volumeUsd: 0, pricingStatus: 'unpriced', priceBasis: [] }); continue; }
    out.push({
      type: 'swap', timestamp: e.timestamp, logIndex: e.logIndex, transactionHash: e.transactionHash,
      deltaA: e.deltaA, deltaB: e.deltaB, soldTokenId: e.soldTokenId, boughtTokenId: e.boughtTokenId,
      volumeUsd, pricingStatus: 'priced', candleEndUnixSeconds: candle,
      priceBasis: [{ tokenId, priceTokenId: HBAR, tier, priceUsd: price, valueUsd: volumeUsd }],
    });
  }
  return out;
}

// ---- rebuild daily + reports over the rolling window ----
function aggregateDaily(events, start, end) {
  const byDay = {};
  for (const e of events) if (e.type === 'swap') { const d = (Number(e.timestamp.split('.')[0]) / DAY | 0) * DAY; (byDay[d] ||= []).push(e); }
  const daily = [];
  for (let c = Math.floor(start / DAY) * DAY; c < end; c += DAY) {
    const ss = byDay[c] || [];
    const priced = ss.filter(x => x.pricingStatus === 'priced').length;
    daily.push({ fromUnixSeconds: c, swaps: ss.length, pricedSwaps: priced, unpricedSwaps: ss.length - priced, volumeUsd: ss.reduce((s, x) => s + (x.volumeUsd || 0), 0) });
  }
  return daily;
}
function eventPages(counts) { let n = 0; for (const k of Object.keys(counts)) n += Math.ceil(counts[k] / 100); return n; }
function reportEntry(pool, from, to) {
  let swaps = 0, priced = 0, vol = 0;
  for (const e of pool.events) if (e.type === 'swap' && Number(e.timestamp) >= from && Number(e.timestamp) < to) { swaps++; if (e.pricingStatus === 'priced') priced++; vol += e.volumeUsd || 0; }
  return { contractId: pool.contractId, swaps, pricedSwaps: priced, unpricedSwaps: swaps - priced, volumeUsd: vol };
}

// ---- main ----
async function main() {
  const started = Date.now();
  log(`refresh start (input=${path.basename(INPUT)}${DRY_RUN ? ', DRY-RUN' : ''})`);
  const data = JSON.parse(fs.readFileSync(INPUT, 'utf8'));
  if (!Array.isArray(data.pools) || !data.reports?.last60Days) throw new Error('input lacks pools/reports');
  const end = data.reports.last60Days.toUnixSecondsExclusive;
  const now = Math.floor(Date.now() / 1000);
  if (now <= end) { log(`no new data (end=${end} now=${now}); nothing to do`); return; }
  const newEnd = now;
  const cut60 = newEnd - WINDOW_DAYS * DAY;
  const cut30 = newEnd - 30 * DAY;

  // Reconstruct the carried price anchors from stored priceBasis (the effective
  // HBAR/USDC candles the engine was last using), so the boundary is seamless.
  const hbarHist = {}, usdcHist = {};
  for (const p of data.pools) for (const e of p.events) {
    if (e.type !== 'swap' || !e.priceBasis) continue;
    for (const b of e.priceBasis) {
      if (b.tokenId === HBAR) hbarHist[e.candleEndUnixSeconds] = b.priceUsd;
      else if (b.tokenId === USDC) usdcHist[e.candleEndUnixSeconds] = b.priceUsd;
    }
  }
  log(`carried anchor candles: HBAR=${Object.keys(hbarHist).length} USDC=${Object.keys(usdcHist).length}; window [${end}, ${newEnd})`);

  // Phase 1: fetch + decode new events for every pool (collect anchor raw swaps).
  const errors = [];
  const perPool = [];
  const anchorRawSwaps = [];
  const newByPool = {};
  for (const pool of data.pools) {
    const cid = pool.contractId;
    const version = (pool.version || 'v2').toLowerCase();
    const top = TOPICS[version] || TOPICS.v2;
    try {
      const chunks = [];
      for (const [kind, topic] of Object.entries(top)) {
        const logs = await fetchLogs(cid, end, newEnd, topic);
        if (kind === 'swap' && cid === USDC_HBAR_POOL) anchorRawSwaps.push(...logs);
        for (const l of logs) { const e = decodeLog(l, version, pool.tokenA.id, pool.tokenB.id); if (e) chunks.push(e); }
      }
      chunks.sort((a, b) => Number(a.timestamp) - Number(b.timestamp) || a.logIndex - b.logIndex);
      newByPool[cid] = chunks;
      perPool.push({ contractId: cid, added: 0, dropped: 0 });
      log(`  ${cid} ${pool.tokenA.symbol}/${pool.tokenB.symbol} (${version}): fetched ${chunks.length}`);
    } catch (e) { errors.push(`${cid}: ${e.message}`); }
  }
  const freshCloses = extractCloses(anchorRawSwaps);
  log(`fresh USDC/HBAR anchor candles: ${Object.keys(freshCloses).length}`);
  if (errors.length) { log(`ABORT (no write): ${errors.join(' | ')}`); process.exitCode = 1; return; }

  // Phase 2: price, append, prune, rebuild per-pool daily + pages.
  for (const pool of data.pools) {
    const cid = pool.contractId;
    const priced = priceEvents(newByPool[cid] || [], pool, hbarHist, usdcHist, freshCloses);
    const existing = new Set(pool.events.map(e => e.transactionHash + ':' + e.logIndex));
    let added = 0;
    for (const e of priced) { const k = e.transactionHash + ':' + e.logIndex; if (existing.has(k)) continue; pool.events.push(e); existing.add(k); added++; }
    const before = pool.events.length;
    pool.events = pool.events.filter(e => Number(e.timestamp) >= cut60);
    pool.events.sort((a, b) => Number(a.timestamp) - Number(b.timestamp) || a.logIndex - b.logIndex);
    const dropped = before - pool.events.length;
    const counts = { swap: 0, mint: 0, burn: 0 };
    for (const e of pool.events) if (counts[e.type] !== undefined) counts[e.type]++;
    pool.daily = aggregateDaily(pool.events, cut60, newEnd);
    pool.eventPages = eventPages(counts);
    const pp = perPool.find(x => x.contractId === cid);
    pp.added = added; pp.dropped = dropped;
  }
  // Phase 3: roll the reports forward (run.js anchors every window on `end`).
  data.reports.last60Days = { fromUnixSeconds: cut60, toUnixSecondsExclusive: newEnd, pools: data.pools.map(p => reportEntry(p, cut60, newEnd)) };
  data.reports.last30Days = { fromUnixSeconds: cut30, toUnixSecondsExclusive: newEnd, pools: data.pools.map(p => reportEntry(p, cut30, newEnd)) };

  // Phase 4: optional independent one-pool verification against a fresh fetch.
  if (VERIFY_CID) {
    const pool = data.pools.find(p => p.contractId === VERIFY_CID);
    if (!pool) throw new Error(`--verify pool ${VERIFY_CID} not in input`);
    const version = (pool.version || 'v2').toLowerCase();
    const top = TOPICS[version];
    const raw = [];
    for (const topic of Object.values(top)) raw.push(...await fetchLogs(VERIFY_CID, end, newEnd, topic));
    const fresh = raw.map(l => decodeLog(l, version, pool.tokenA.id, pool.tokenB.id)).filter(Boolean);
    const freshKey = new Map(fresh.map(e => [e.transactionHash + ':' + e.logIndex, e]));
    let matched = 0, missing = 0, fieldBad = 0;
    for (const e of pool.events) {
      if (Number(e.timestamp) < end) continue; // only the freshly appended window
      const f = freshKey.get(e.transactionHash + ':' + e.logIndex);
      if (!f) { missing++; continue; }
      matched++;
      for (const fld of ['type', 'timestamp', 'logIndex', 'deltaA', 'deltaB', 'soldTokenId', 'boughtTokenId']) if (String(f[fld]) !== String(e[fld])) { fieldBad++; break; }
    }
    log(`VERIFY ${VERIFY_CID}: appended-window matched=${matched} missing=${missing} fieldMismatches=${fieldBad}`);
    if (fieldBad) { log(`VERIFY FAILED (decode mismatch) for ${VERIFY_CID}; aborting (no write)`); process.exitCode = 1; return; }
    if (missing) log(`VERIFY WARN for ${VERIFY_CID}: ${missing} appended event(s) not yet indexed by the mirror (lag); proceeding`);
    else log(`VERIFY OK for ${VERIFY_CID}`);
  }

  // Phase 5: atomic write.
  if (!DRY_RUN) {
    const tmp = INPUT + '.tmp';
    fs.writeFileSync(tmp, JSON.stringify(data));
    fs.renameSync(tmp, INPUT);
  }
  const dur = ((Date.now() - started) / 1000).toFixed(1);
  log(`refresh done in ${dur}s: end ${end} -> ${newEnd}, window=[${cut60}, ${newEnd}]; ` + perPool.map(p => `${p.contractId} +${p.added}/-${p.dropped}`).join(', ') + (DRY_RUN ? ' (dry-run, not written)' : ''));
}
main().catch(e => { log(`refresh error: ${e.stack || e.message}`); process.exitCode = 1; });
