#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.dirname(here);
const outDir = path.join(here, 'out');
const BENCHMARK_APR = 3.2; // Spec constant; current live staking APR is unverified.
const STADER_FALLBACK_APR = 6.54; // Research page observation, not a realized rate.
const XSAUCE_APR = 3.2; // Research trailing 30-day estimate.
const REWARDS_URL = 'https://api.saucerswap.finance/v2/rewards';
// DefiLlama's Hedera adapter identifies this live StakePoolsManager contract.
// The research candidate 0.0.2917554 returns 404 from Hedera Mirror Node.
const STADER_CONTRACT = '0.0.1412503';
const STADER_ADDRESS = '0x0000000000000000000000000000000000158d97';
const MIRROR_URL = 'https://mainnet.mirrornode.hedera.com/api/v1';
const now = new Date();
const ts = now.toISOString();
const PENDING = 'PENDING_DATA';
const UNVERIFIED = 'UNVERIFIED';

function args() {
  const values = process.argv.slice(2);
  const i = values.indexOf('--input');
  if (i >= 0 && !values[i + 1]) throw new Error('--input needs a path');
  if (i >= 0) {
    const requested = values[i + 1];
    const local = path.resolve(requested);
    if (fs.existsSync(local)) return local;
    if (!path.isAbsolute(requested) && fs.existsSync(path.join(here, requested))) return path.join(here, requested);
    throw new Error(`Input not found: ${requested}`);
  }
  for (const name of ['market-backfill-v2.json', 'market-backfill.json']) {
    for (const base of [process.cwd(), here, path.join(here, 'input')]) {
      const candidate = path.join(base, name);
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  throw new Error('No market-backfill-v2.json or market-backfill.json found');
}

function finite(x) { return typeof x === 'number' && Number.isFinite(x) ? x : null; }
function num(x) { const n = Number(x); return Number.isFinite(n) ? n : null; }
function round(x, d = 6) { return finite(x) === null ? null : Number(x.toFixed(d)); }
function median(xs) {
  const a = xs.filter(x => finite(x) !== null).sort((x, y) => x - y);
  if (!a.length) return null;
  const m = Math.floor(a.length / 2);
  return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
}
function verdict(id, asset, label, reason, readings = {}, action = null) {
  return { id, lane: 'route', asset, chain: 'hedera', label, reason, readings, action, ts };
}
async function jsonFetch(url, options = {}) {
  const response = await fetch(url, { ...options, signal: AbortSignal.timeout(9000), headers: { accept: 'application/json', ...options.headers } });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}
async function liveRewards() {
  try {
    const all = await jsonFetch(REWARDS_URL);
    if (!Array.isArray(all)) throw new Error('Unexpected rewards response');
    const active = all.filter(e => e.startTimestamp <= now.getTime() / 1000 && now.getTime() / 1000 < e.endTimestamp);
    const epoch = active.sort((a, b) => b.startTimestamp - a.startTimestamp)[0];
    if (!epoch) throw new Error('No epoch covering current time');
    const inputs = typeof epoch.inputsJson === 'string' ? JSON.parse(epoch.inputsJson) : epoch.inputsJson;
    if (!Array.isArray(inputs?.pools) || !inputs?.rewards) throw new Error('No pool allocations');
    return { status: 'LIVE', epoch: epoch.epochNumber, start: new Date(epoch.startTimestamp * 1000).toISOString(), end: new Date(epoch.endTimestamp * 1000).toISOString(), pools: inputs.pools, budgets: inputs.rewards };
  } catch (e) { return { status: UNVERIFIED, reason: `LARI fetch failed: ${e.message}` }; }
}
async function staderRate() {
  try {
    const info = await jsonFetch(`${MIRROR_URL}/contracts/${STADER_CONTRACT}`);
    if (info?.evm_address?.toLowerCase() !== STADER_ADDRESS) throw new Error('Stake manager address did not match');
    const call = data => jsonFetch(`${MIRROR_URL}/contracts/call`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ block: 'latest', data, to: STADER_ADDRESS }) });
    // getExchangeRate() = 0xe6aa216c; decimals() = 0x313ce567.
    const [rate, decimals] = await Promise.all([call('0xe6aa216c'), call('0x313ce567')]);
    if (!/^0x[0-9a-f]+$/i.test(rate.result) || !/^0x[0-9a-f]+$/i.test(decimals.result)) throw new Error('Invalid contract call result');
    const raw = BigInt(rate.result), scale = BigInt(decimals.result);
    if (raw <= 0n || scale !== 100000000n) throw new Error('Unexpected on-chain exchange-rate scale');
    return { status: 'LIVE', contractId: STADER_CONTRACT, hbarPerHbarx: round(Number(raw) / Number(scale), 8), raw: raw.toString(), scale: scale.toString(), source: `${MIRROR_URL}/contracts/call` };
  } catch (e) { return { status: UNVERIFIED, contractId: STADER_CONTRACT, reason: `getExchangeRate() unavailable: ${e.message}` }; }
}
function rewardForPool(id, liquidityUsd, rewards, prices) {
  if (rewards.status !== 'LIVE') return { status: UNVERIFIED, aprPct: null, reason: rewards.reason };
  const rows = rewards.pools.filter(r => r.contractId === id);
  if (!rows.length) return { status: PENDING, aprPct: null, reason: 'No current epoch allocation for this pool' };
  let usd = 0;
  const allocations = [];
  for (const row of rows) {
    const budget = num(rewards.budgets[row.currency]);
    const price = finite(prices[row.currency]);
    const weight = num(row.weight);
    if (budget === null || price === null || weight === null) return { status: PENDING, aprPct: null, reason: `Missing ${row.currency} budget or price` };
    const amount = budget * weight / 100;
    usd += amount * price;
    allocations.push({ token: row.currency, amount: round(amount), usd: round(amount * price) });
  }
  const days = (Date.parse(rewards.end) - Date.parse(rewards.start)) / 86400000;
  if (!(liquidityUsd > 0 && days > 0)) return { status: PENDING, aprPct: null, reason: 'Missing liquidity or epoch duration' };
  return { status: 'LIVE_ESTIMATE', epoch: rewards.epoch, allocations, epochRewardUsd: round(usd), aprPct: round(usd / liquidityUsd * 100 * 365 / days), note: 'Projected current epoch allocation over snapshot TVL; position eligibility and payout unverified' };
}
function rewardFromInput(id, liquidityUsd, source) {
  if (!source) return null;
  const rows = Array.isArray(source) ? source : Array.isArray(source.pools) ? source.pools : Array.isArray(source.allocations) ? source.allocations : null;
  const entry = rows?.find(r => r.contractId === id || r.poolContractId === id) ?? source[id];
  if (!entry || typeof entry !== 'object') return null;
  const apr = finite(entry.aprPct) ?? finite(entry.rewardAprPct);
  if (apr !== null) return { status: 'INPUT_ESTIMATE', aprPct: round(apr), source: 'Backfill rewards section' };
  const value = finite(entry.allocationUsd) ?? finite(entry.rewardUsd) ?? finite(entry.valueUsd);
  const days = finite(entry.epochDays) ?? finite(source.epochDays);
  if (value !== null && days > 0 && liquidityUsd > 0) return { status: 'INPUT_ESTIMATE', aprPct: round(value / liquidityUsd * 100 * 365 / days), allocationUsd: round(value), epochDays: days, source: 'Backfill rewards section' };
  return { status: PENDING, aprPct: null, reason: 'Backfill rewards entry lacks APR or allocation value and epoch duration' };
}
function swapPrice(event, pool) {
  const a = Math.abs(Number(event.deltaA)) / 10 ** pool.tokenA.decimals;
  const b = Math.abs(Number(event.deltaB)) / 10 ** pool.tokenB.decimals;
  return a > 0 && b > 0 && Number.isFinite(a) && Number.isFinite(b) ? b / a : null;
}
function flow(pool, events, from) {
  const relevant = events.filter(e => (e.type === 'mint' || e.type === 'burn') && Number(e.timestamp) >= from);
  let usd = 0;
  let amountEvents = 0;
  for (const e of relevant) {
    const a = Number(e.deltaA) / 10 ** pool.tokenA.decimals;
    const b = Number(e.deltaB) / 10 ** pool.tokenB.decimals;
    if (!Number.isFinite(a) || !Number.isFinite(b)) continue;
    if (a === 0 && b === 0) continue;
    const value = a * pool.tokenA.priceUsd + b * pool.tokenB.priceUsd;
    if (Number.isFinite(value)) { usd += value; amountEvents++; }
  }
  return { netUsdAtSnapshotPrices: round(usd), pctOfCurrentTvl: pool.liquidityUsd > 0 ? round(usd / pool.liquidityUsd * 100) : null, amountEvents, status: amountEvents ? 'ESTIMATE' : PENDING };
}
function managed(swaps, entry, feeFraction, liquidityUsd, days) {
  if (!(entry > 0 && liquidityUsd > 0)) return { status: PENDING };
  let center = entry, inRange = 0, recenters = 0, inVolume = 0, totalVolume = 0;
  for (const s of swaps) {
    const p = s.price;
    const volume = finite(s.volumeUsd) ?? 0;
    totalVolume += volume;
    const inside = p >= center * 0.8 && p <= center * 1.2;
    if (inside) { inRange++; inVolume += volume; }
    // Twenty percent of the half-range (0.2 of entry) is a 0.04 entry-price buffer.
    if (p <= center * 0.84 || p >= center * 1.16) { center = p; recenters++; }
  }
  const feeYieldPct = inVolume * feeFraction * 5 / 6 / liquidityUsd * 100;
  const recenterCostPct = recenters * feeFraction * 0.5 * 100;
  return { status: 'SIMULATED', rangePct: 20, edgeBufferPctOfEntry: 4, timeInRangePct: UNVERIFIED, observedSwapsInRangePct: swaps.length ? round(inRange / swaps.length * 100) : null, recenters, inRangeVolumeUsd: round(inVolume), totalVolumeUsd: round(totalVolume), feeYieldPct: round(feeYieldPct), recenterCostPct: round(recenterCostPct), netBeforeRewardsAndRangeInventoryPct: round(feeYieldPct - recenterCostPct), netBeforeRewardsAndRangeInventoryAprPct: round((feeYieldPct - recenterCostPct) * 365 / days), limitation: 'Exact time in range and concentrated-liquidity inventory P&L cannot be recovered from swaps alone' };
}
function poolWindow(pool, report, days, end, rewards) {
  const start = end - days * 86400;
  const swaps = pool.events.filter(e => e.type === 'swap' && Number(e.timestamp) >= start && Number(e.timestamp) < end)
    .map(e => ({ timestamp: Number(e.timestamp), price: swapPrice(e, pool), volumeUsd: finite(e.volumeUsd) }))
    .filter(e => e.price !== null).sort((a, b) => a.timestamp - b.timestamp);
  const first = median(swaps.slice(0, 10).map(e => e.price));
  const last = median(swaps.slice(-10).map(e => e.price));
  const k = first && last ? last / first : null;
  const il = k ? (2 * Math.sqrt(k) / (1 + k) - 1) * 100 : null;
  const reported = report?.pools?.find(x => x.contractId === pool.contractId);
  const volume = finite(reported?.volumeUsd);
  const feeFraction = pool.feeBps / 10000;
  const fees = volume !== null && pool.liquidityUsd > 0 ? volume * feeFraction * 5 / 6 / pool.liquidityUsd * 100 : null;
  const rewardApr = finite(rewards.aprPct);
  const rewardPeriod = rewardApr === null ? null : rewardApr * days / 365;
  const net = fees === null || il === null || rewardPeriod === null ? null : fees + rewardPeriod + il;
  const managedResult = pool.version?.toLowerCase() === 'v2' ? managed(swaps, first, feeFraction, pool.liquidityUsd, days) : null;
  if (managedResult?.status === 'SIMULATED') {
    managedResult.netWithRewardAndFullRangeIlProxyPct = rewardPeriod === null || il === null ? null : round(managedResult.netBeforeRewardsAndRangeInventoryPct + rewardPeriod + il);
    managedResult.netWithRewardAndFullRangeIlProxyAprPct = managedResult.netWithRewardAndFullRangeIlProxyPct === null ? null : round(managedResult.netWithRewardAndFullRangeIlProxyPct * 365 / days);
  }
  return { days, start: new Date(start * 1000).toISOString(), end: new Date(end * 1000).toISOString(), swapCount: swaps.length,
    startPriceTokenBPerTokenA: round(first, 12), endPriceTokenBPerTokenA: round(last, 12), priceRatio: round(k),
    volumeUsd: round(volume), feeYieldPct: round(fees), feeAprPct: fees === null ? null : round(fees * 365 / days),
    rewardYieldPct: round(rewardPeriod), rewardAprPct: round(rewardApr), impermanentLossPct: round(il),
    netVsHoldPct: round(net), netVsHoldAprPct: net === null ? null : round(net * 365 / days),
    netVsStakingAprPct: net === null ? null : round(net * 365 / days - BENCHMARK_APR), managedRange: managedResult };
}
function poolRoute(pool, data, rewards, prices, end) {
  const id = `lp-${pool.contractId}`;
  const asset = `${pool.tokenA.symbol}/${pool.tokenB.symbol}`;
  const allocation = rewardFromInput(pool.contractId, pool.liquidityUsd, data.rewards) ?? rewardForPool(pool.contractId, pool.liquidityUsd, rewards, prices);
  const w30 = poolWindow(pool, data.reports?.last30Days, 30, end, allocation);
  const w60 = poolWindow(pool, data.reports?.last60Days, 60, end, allocation);
  const swaps7 = pool.events.filter(e => e.type === 'swap' && Number(e.timestamp) >= end - 7 * 86400 && Number(e.timestamp) < end);
  const volume7 = swaps7.some(e => finite(e.volumeUsd) === null) ? null : swaps7.reduce((sum, e) => sum + e.volumeUsd, 0);
  const fee7 = pool.liquidityUsd > 0 && volume7 !== null ? volume7 * pool.feeBps / 10000 * 5 / 6 / pool.liquidityUsd * 100 : null;
  const fee30Weekly = w30.feeYieldPct === null ? null : w30.feeYieldPct * 7 / 30;
  const trendRatio = fee7 !== null && fee30Weekly > 0 ? fee7 / fee30Weekly : null;
  const lp24h = flow(pool, pool.events, end - 86400);
  const lp7d = flow(pool, pool.events, end - 7 * 86400);
  const tokenTrusted = token => {
    const registry = data.tokens?.find(t => t.id === token.id);
    const value = [token, registry].find(t => t && (typeof t.trusted === 'boolean' || typeof t.untrusted === 'boolean'));
    return typeof value?.trusted === 'boolean' ? value.trusted : typeof value?.untrusted === 'boolean' ? !value.untrusted : null;
  };
  const trustA = tokenTrusted(pool.tokenA), trustB = tokenTrusted(pool.tokenB);
  const trusted = trustA === false || trustB === false ? false : trustA === true && trustB === true ? true : null;
  const swapFeesRoundTripPct = round(pool.feeBps / 100); // One pool-tier swap each way, if required.
  const readings = { status: ['LIVE_ESTIMATE', 'INPUT_ESTIMATE'].includes(allocation.status) ? 'PARTIAL' : PENDING, poolId: pool.contractId, version: pool.version,
    feeTierPct: round(pool.feeBps / 100), liquidityUsd: round(pool.liquidityUsd), tokenTrust: trusted === null ? PENDING : trusted,
    reward: allocation, windows: { d30: w30, d60: w60 }, feeTrend: { feeYield7dPct: round(fee7), feeYield30dWeeklyPct: round(fee30Weekly), ratio: round(trendRatio) },
    liquidityFlow: { h24: lp24h, d7: lp7d, method: 'Signed token deltas at snapshot prices; V2 collection events may make flows incomplete' },
    breakEven: { days: PENDING, swapFeesRoundTripPct, priceImpactPct: PENDING, reason: 'Position size, entry/exit hops and executable price impact are unspecified' } };
  let label = 'WAIT', reason = 'Reward or risk data is missing, so a supply verdict is not verified';
  if (trusted === false) { label = 'AVOID'; reason = 'A pool token is flagged untrusted'; }
  else if (pool.liquidityUsd < 50000) { label = 'AVOID'; reason = 'Pool liquidity is below $50,000'; }
  else if (lp24h.status === 'ESTIMATE' && lp24h.pctOfCurrentTvl < -25) { label = 'AVOID'; reason = 'Estimated 24-hour liquidity outflow exceeds 25% of current TVL'; }
  else if (w30.netVsHoldPct !== null && w30.netVsHoldPct < 0) { label = 'AVOID'; reason = '30-day net return versus holding the tokens is negative'; }
  else if (w30.netVsHoldAprPct !== null && w30.netVsHoldAprPct > BENCHMARK_APR && trendRatio !== null && trendRatio >= 0.5 && trusted === true) {
    label = 'SUPPLY'; reason = 'Net yield beats staking with steady fees and verified token trust';
  } else if (trusted === null) reason = 'Token trust flags are missing, so this pool cannot be recommended';
  else if (trendRatio !== null && trendRatio < 0.5) reason = 'Recent fees are less than half the 30-day pace';
  else if (w30.netVsHoldAprPct !== null && w30.netVsHoldAprPct <= BENCHMARK_APR) reason = '30-day net yield does not beat the staking benchmark';
  return verdict(id, asset, label, reason, readings);
}
function gapRoute(id, asset, reason, extra = {}) { return verdict(id, asset, 'WAIT', reason, { status: PENDING, windows: { d30: { days: 30, status: PENDING }, d60: { days: 60, status: PENDING } }, breakEven: { days: PENDING }, ...extra }); }
function rank(route) {
  const order = { TOP_PICK: 0, SUPPLY: 1, STAY_PUT: 2, WAIT: 3, AVOID: 4 };
  return [order[route.label], -(route.readings?.windows?.d30?.netVsHoldAprPct ?? -Infinity), route.id];
}
function fmt(x, suffix = '') { return typeof x === 'number' ? `${x.toFixed(2)}${suffix}` : '—'; }
function report(routes, input, live, stader) {
  const top = routes.find(r => r.label === 'TOP_PICK');
  const headline = top ? `TOP_PICK — ${top.asset}: ${top.reason}` : 'STAY_PUT — Nothing beats native staking right now. No alternative clears the available-data gates.';
  const lines = ['# HubX DeFi routes', '', `Generated: ${ts}`, `Input: ${path.basename(input)}`, '', `## Overall verdict`, '', headline, '',
    '## Ranked routes', '', '| Rank | Route | Verdict | 30d net APR vs hold | 60d net APR vs hold | V2 managed net proxy APR, 30d | Break-even days | Reason |', '| ---: | --- | --- | ---: | ---: | ---: | ---: | --- |'];
  routes.forEach((r, i) => lines.push(`| ${i + 1} | ${r.asset} | ${r.label} | ${fmt(r.readings?.windows?.d30?.netVsHoldAprPct, '%')} | ${fmt(r.readings?.windows?.d60?.netVsHoldAprPct, '%')} | ${fmt(r.readings?.windows?.d30?.managedRange?.netWithRewardAndFullRangeIlProxyAprPct, '%')} | ${fmt(r.readings?.breakEven?.days)} | ${r.reason} |`));
  lines.push('', '## Data gaps', '');
  const gaps = [
    `Native staking ${BENCHMARK_APR}% APR is a spec constant, not a verified live rate.`,
    stader.status === 'LIVE' ? `Stader exchange rate is live at ${stader.hbarPerHbarx} HBAR/HBARX; a single rate cannot establish 7d or 30d realized APR, so ${STADER_FALLBACK_APR}% remains an unverified fallback.` : `Stader getExchangeRate(): ${stader.reason}; ${STADER_FALLBACK_APR}% APR is an unverified page observation.`,
    live.status === 'LIVE' ? 'LARI is a projected current-epoch allocation; position eligibility, accrued claims, historical rewards and payout are unverified.' : `LARI: ${live.reason}.`,
    'The backfill has no token trust flags, so LP pools cannot receive SUPPLY or TOP_PICK.',
    'Position size, execution path and V2 depth are missing; price impact and break-even days are PENDING_DATA.',
    'Exact V2 time in range and concentrated-liquidity inventory P&L are unavailable from swap events; the report includes an observed-swap share and a full-range IL proxy.',
    'LP flow uses token deltas at snapshot prices; V2 burn and collection accounting may be incomplete.',
    'HBAR/USDC V2, HBAR/SAUCE V2, and USDC/USDT0 V2 need their pool backfill if absent.'
  ];
  for (const g of gaps) lines.push(`- ${g}`);
  for (const r of routes) if (r.readings?.reward?.status === PENDING) lines.push(`- ${r.asset}: ${r.readings.reward.reason}.`);
  lines.push('', '## Sources', '',
    `- [SaucerSwap current LARI epoch](${REWARDS_URL})`,
    `- [Hedera Mirror Node Stader stake manager](${MIRROR_URL}/contracts/${STADER_CONTRACT})`,
    '- [Stader Hedera staking audit](https://www.staderlabs.com/docs/Halborn/StaderLabs_Hedera_Stader_Protocol_v3_Smart_Contract_Security_Audit%20final%20.pdf)',
    '- [DefiLlama Hedera Stader adapter](https://github.com/DefiLlama/dimension-adapters/blob/master/fees/stader.ts)',
    '- Local input: the supplied market-backfill JSON; route mechanics and static rates: Hedera_Yield_Routes_Research.md.', '');
  lines.push('## Method', '', 'LP fees use volume × fee tier × 5/6 ÷ snapshot liquidity. Full-range IL uses the first and last 10 swap-price medians. The V2 managed range starts at ±20%; it recenters when a swap reaches ±16%, charges one pool-tier swap fee on half the position, and earns fees only on observed in-range swaps. Rewards use the current LARI epoch only. No transactions or wallet calls are made.', '');
  return lines.join('\n');
}

async function main() {
  const input = args();
  const data = JSON.parse(fs.readFileSync(input, 'utf8'));
  if (!Array.isArray(data.pools) || !data.reports?.last30Days || !data.reports?.last60Days) throw new Error('Input lacks pools or 30/60-day reports');
  const end = data.reports.last60Days.toUnixSecondsExclusive;
  if (!Number.isFinite(end)) throw new Error('Missing report end time');
  const prices = Object.fromEntries((data.tokens || []).map(t => [t.symbol, finite(t.priceUsd)]));
  const hbarToken = data.pools.flatMap(p => [p.tokenA, p.tokenB]).find(t => t.symbol === 'HBAR');
  prices.HBAR = finite(hbarToken?.priceUsd);
  const [live, stader] = await Promise.all([liveRewards(), staderRate()]);
  const routes = [
    verdict('native-hbar-staking', 'HBAR', 'WAIT', 'Native staking is the benchmark; its current rate is unverified', { status: UNVERIFIED, aprPct: BENCHMARK_APR, source: 'Spec constant', windows: { d30: { days: 30, aprPct: BENCHMARK_APR, yieldPct: round(BENCHMARK_APR * 30 / 365) }, d60: { days: 60, aprPct: BENCHMARK_APR, yieldPct: round(BENCHMARK_APR * 60 / 365) } }, breakEven: { days: PENDING, reason: 'Network transaction fee is unknown' } }),
    verdict('stader-hbarx', 'HBARX', 'WAIT', 'HBARX realized yield is unverified', { status: UNVERIFIED, tokenId: '0.0.834116', exchangeRate: stader, aprPct: STADER_FALLBACK_APR, protocolRewardFeePct: 10, exitWaitHours: 24, windows: { d30: { days: 30, estimatedYieldPct: round(STADER_FALLBACK_APR * 30 / 365), status: UNVERIFIED }, d60: { days: 60, estimatedYieldPct: round(STADER_FALLBACK_APR * 60 / 365), status: UNVERIFIED } }, breakEven: { days: PENDING, reason: 'Realized yield and exit costs are unknown' } })
  ];
  for (const pool of data.pools) routes.push(poolRoute(pool, data, live, prices, end));
  const names = new Set(data.pools.filter(p => p.version?.toLowerCase() === 'v2').map(p => [p.tokenA.symbol, p.tokenB.symbol].sort().join('/').toUpperCase()));
  for (const [id, a, b] of [['hbar-usdc-v2', 'HBAR', 'USDC'], ['hbar-sauce-v2', 'HBAR', 'SAUCE'], ['usdc-usdt0-v2', 'USDC', 'USDT0']]) {
    if (!names.has([a, b].sort().join('/').toUpperCase())) routes.push(gapRoute(id, `${a}/${b}`, 'Pool backfill is missing', { reward: live.status === 'LIVE' ? 'Allocation may exist but pool TVL and history are missing' : UNVERIFIED }));
  }
  routes.push(verdict('xsauce', 'xSAUCE', 'WAIT', 'Estimated xSAUCE return is unverified and has SAUCE price risk', { status: UNVERIFIED, tokenId: '0.0.1460200', aprPct: XSAUCE_APR, windows: { d30: { days: 30, estimatedYieldPct: round(XSAUCE_APR * 30 / 365), status: UNVERIFIED }, d60: { days: 60, estimatedYieldPct: round(XSAUCE_APR * 60 / 365), status: UNVERIFIED } }, breakEven: { days: PENDING, reason: 'Entry asset and network cost are unknown' } }));
  routes.push(gapRoute('ichi-vaults', 'ICHI vaults', 'Unverified returns'));
  routes.push(gapRoute('bonzo-vaults', 'Bonzo Vaults', 'Unverified returns'));
  const excluded = { status: 'EXCLUDED', windows: { d30: { days: 30, status: PENDING }, d60: { days: 60, status: PENDING } }, breakEven: { days: PENDING } };
  routes.push(verdict('bonzo-lend', 'Bonzo Lend', 'AVOID', 'Exploited July 11 2026 in a $9.05 million oracle attack', excluded));
  routes.push(verdict('hliquity', 'HLiquity', 'AVOID', 'Allowance-draining warning; excluded', excluded));
  routes.push(verdict('looping', 'HBARX looping', 'AVOID', 'No safe lending market on Hedera', excluded));
  const supplied = routes.filter(r => r.label === 'SUPPLY').sort((a, b) => b.readings.windows.d30.netVsHoldAprPct - a.readings.windows.d30.netVsHoldAprPct);
  if (supplied.length) { supplied[0].label = 'TOP_PICK'; supplied[0].reason = `Highest verified 30-day net APR among supply routes`; }
  else { routes[0].label = 'STAY_PUT'; routes[0].reason = 'Nothing beats native staking right now'; }
  routes.sort((a, b) => { const x = rank(a), y = rank(b); return x[0] - y[0] || x[1] - y[1] || x[2].localeCompare(y[2]); });
  fs.mkdirSync(outDir, { recursive: true });
  fs.writeFileSync(path.join(outDir, 'routes.json'), JSON.stringify(routes, null, 2) + '\n');
  fs.writeFileSync(path.join(outDir, 'REPORT.md'), report(routes, input, live, stader));
  console.log(`Wrote ${routes.length} routes to ${outDir}`);
}
main().catch(e => { console.error(e.message); process.exitCode = 1; });
