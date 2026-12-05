#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { nativeStakingRate, poolLiquidities, tokenRisks } from './risk.js';
import { pegReading, STABLECOIN_IDS } from './peg.js';
import { applyActions, actionSection } from './actions.js';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.dirname(here);
const outDir = path.join(here, 'out');
let BENCHMARK_APR = 3.2; // Spec fallback; replaced by live network/node data when available.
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
const MANAGED_WIN_MARGIN_PCT = 0.5; // Managed range must beat full range by this much on both windows.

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
    const call = (data, block = 'latest') => jsonFetch(`${MIRROR_URL}/contracts/call`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ block: String(block), data, to: STADER_ADDRESS }) });
    // getExchangeRate() = 0xe6aa216c; decimals() = 0x313ce567.
    const [rate, decimals, latest] = await Promise.all([call('0xe6aa216c'), call('0x313ce567'), jsonFetch(`${MIRROR_URL}/blocks?limit=1&order=desc`)]);
    if (!/^0x[0-9a-f]+$/i.test(rate.result) || !/^0x[0-9a-f]+$/i.test(decimals.result)) throw new Error('Invalid contract call result');
    const raw = BigInt(rate.result), scale = BigInt(decimals.result);
    if (raw <= 0n || scale !== 100000000n) throw new Error('Unexpected on-chain exchange-rate scale');
    const currentBlock = latest.blocks?.[0];
    if (!currentBlock?.number || !currentBlock.timestamp?.to) throw new Error('Latest block timestamp unavailable');
    const currentSeconds = Number(currentBlock.timestamp.to);
    const realized = {};
    await Promise.all([7, 30, 60].map(async days => {
      try {
        const target = Math.floor(currentSeconds - days * 86400);
        const blocks = await jsonFetch(`${MIRROR_URL}/blocks?timestamp=lte:${target}&limit=1&order=desc`);
        const block = blocks.blocks?.[0];
        if (!block?.number || !block.timestamp?.to) throw new Error('Historical block unavailable');
        const past = await call('0xe6aa216c', block.number);
        if (!/^0x[0-9a-f]+$/i.test(past.result)) throw new Error('Invalid historical rate');
        const pastRaw = BigInt(past.result);
        if (pastRaw <= 0n) throw new Error('Zero historical rate');
        const elapsedDays = (currentSeconds - Number(block.timestamp.to)) / 86400;
        realized[`d${days}`] = { status: 'LIVE', block: block.number, timestamp: new Date(Number(block.timestamp.to) * 1000).toISOString(), hbarPerHbarx: round(Number(pastRaw) / Number(scale), 8), elapsedDays: round(elapsedDays), yieldPct: round((Number(raw) / Number(pastRaw) - 1) * 100), aprPct: round((Number(raw) / Number(pastRaw) - 1) * 365 / elapsedDays * 100), feeTreatment: 'Exchange-rate appreciation is already net of Stader reward fee' };
      } catch (e) { realized[`d${days}`] = { status: UNVERIFIED, reason: e.message }; }
    }));
    return { status: 'LIVE', contractId: STADER_CONTRACT, hbarPerHbarx: round(Number(raw) / Number(scale), 8), raw: raw.toString(), scale: scale.toString(), currentBlock: currentBlock.number, currentTimestamp: new Date(currentSeconds * 1000).toISOString(), realized, source: `${MIRROR_URL}/contracts/call` };
  } catch (e) { return { status: UNVERIFIED, contractId: STADER_CONTRACT, reason: `getExchangeRate() unavailable: ${e.message}` }; }
}
function rewardForPool(id, liquidityUsd, rewards, prices) {
  if (rewards.status !== 'LIVE') return { status: UNVERIFIED, aprPct: null, reason: rewards.reason };
  const rows = rewards.pools.filter(r => r.contractId === id);
  if (!rows.length) return { status: 'LIVE_ZERO', aprPct: 0, epoch: rewards.epoch, epochRewardUsd: 0, reason: 'No current-epoch LARI allocation' };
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
  return { status: 'LIVE_ESTIMATE', epoch: rewards.epoch, allocations, epochRewardUsd: round(usd), aprPct: round(usd / liquidityUsd * 100 * 365 / days), note: 'Projected current epoch allocation over live pool balances valued at backfill snapshot prices; position eligibility and payout unverified' };
}
function rewardFromInput(id, liquidityUsd, source) {
  if (!source) return null;
  const rows = Array.isArray(source) ? source : Array.isArray(source.pools) ? source.pools : Array.isArray(source.allocations) ? source.allocations : null;
  const entry = rows?.find(r => r.contractId === id || r.poolContractId === id) ?? source[id];
  if (!entry || typeof entry !== 'object') return null;
  const value = finite(entry.allocationUsd) ?? finite(entry.rewardUsd) ?? finite(entry.valueUsd);
  const days = finite(entry.epochDays) ?? finite(source.epochDays);
  if (value !== null && days > 0 && liquidityUsd > 0) return { status: 'INPUT_ESTIMATE', aprPct: round(value / liquidityUsd * 100 * 365 / days), allocationUsd: round(value), epochDays: days, source: 'Backfill rewards section' };
  if (finite(entry.aprPct) !== null || finite(entry.rewardAprPct) !== null)
    return { status: PENDING, aprPct: null, reason: 'Backfill APR lacks an allocation value and epoch duration to recompute against live pool TVL' };
  return { status: PENDING, aprPct: null, reason: 'Backfill rewards entry lacks an allocation value and epoch duration' };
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
  return { netUsdAtSnapshotPrices: round(usd), pctOfCurrentTvl: pool.liquidityUsd > 0 ? round(usd / pool.liquidityUsd * 100) : null, amountEvents, status: amountEvents ? 'ESTIMATE' : 'NO_LP_EVENTS_IN_BACKFILL_WINDOW' };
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
function poolRoute(pool, data, rewards, prices, end, risks, liquidity) {
  const id = `lp-${pool.contractId}`;
  const asset = `${pool.tokenA.symbol}/${pool.tokenB.symbol}`;
  // The backfill's liquidityUsd was calculated from SaucerSwap REST amountA/amountB.
  // Use live Mirror Node pool balances for every TVL denominator; fail closed if unavailable.
  const liveLiquidityUsd = liquidity?.status === 'LIVE_BALANCES_SNAPSHOT_PRICES' ? finite(liquidity.liquidityUsd) : null;
  const scoredPool = { ...pool, liquidityUsd: liveLiquidityUsd };
  const allocation = rewardFromInput(pool.contractId, liveLiquidityUsd, data.rewards) ?? rewardForPool(pool.contractId, liveLiquidityUsd, rewards, prices);
  const w30 = poolWindow(scoredPool, data.reports?.last30Days, 30, end, allocation);
  const w60 = poolWindow(scoredPool, data.reports?.last60Days, 60, end, allocation);
  const swaps7 = pool.events.filter(e => e.type === 'swap' && Number(e.timestamp) >= end - 7 * 86400 && Number(e.timestamp) < end);
  const volume7 = swaps7.some(e => finite(e.volumeUsd) === null) ? null : swaps7.reduce((sum, e) => sum + e.volumeUsd, 0);
  const fee7 = liveLiquidityUsd > 0 && volume7 !== null ? volume7 * pool.feeBps / 10000 * 5 / 6 / liveLiquidityUsd * 100 : null;
  const fee30Weekly = w30.feeYieldPct === null ? null : w30.feeYieldPct * 7 / 30;
  const trendRatio = fee7 !== null && fee30Weekly > 0 ? fee7 / fee30Weekly : null;
  const lp24h = flow(scoredPool, pool.events, end - 86400);
  const lp7d = flow(scoredPool, pool.events, end - 7 * 86400);
  const depeg = Object.fromEntries([pool.tokenA, pool.tokenB].filter(t => STABLECOIN_IDS.has(t.id)).map(t => [t.symbol, pegReading(t)]));
  const blockedPeg = Object.entries(depeg).filter(([, r]) => r.status === 'BLOCK');
  const unresolvedPeg = Object.entries(depeg).filter(([, r]) => r.status === 'UNRESOLVED');
  const tokenTrusted = token => risks[token.symbol]?.trusted ?? null;
  const trustA = tokenTrusted(pool.tokenA), trustB = tokenTrusted(pool.tokenB);
  const trusted = trustA === false || trustB === false ? false : trustA === true && trustB === true ? true : null;
  const fullApr = w30.netVsHoldAprPct;
  const managedApr = w30.managedRange?.netWithRewardAndFullRangeIlProxyAprPct ?? null;
  const fullApr60 = w60.netVsHoldAprPct;
  const managedApr60 = w60.managedRange?.netWithRewardAndFullRangeIlProxyAprPct ?? null;
  // Full range is the verified choice; managed only wins with a clear margin on both windows.
  const managedWins = managedApr !== null && fullApr !== null && managedApr60 !== null && fullApr60 !== null
    && managedApr - fullApr >= MANAGED_WIN_MARGIN_PCT && managedApr60 - fullApr60 >= MANAGED_WIN_MARGIN_PCT;
  const selected = managedWins ? 'managed-range' : 'full-range';
  const strategyReason = pool.version?.toLowerCase() !== 'v2' ? 'V1 only supports full-range liquidity' :
    selected === 'managed-range' ? `Managed-range proxy beats full range by at least ${MANAGED_WIN_MARGIN_PCT}pp on both windows, but inventory P&L is unverified` :
    w30.managedRange?.recenters > 0 && fullApr !== null && managedApr !== null ? `Full range is the verified choice; managed proxy does not clear the ${MANAGED_WIN_MARGIN_PCT}pp margin on both windows` :
    'Full range is the better verified choice on available data';
  const swapFeesRoundTripPct = round(pool.feeBps / 100); // One pool-tier swap each way, if required.
  const readings = { status: liveLiquidityUsd > 0 && ['LIVE_ESTIMATE', 'LIVE_ZERO', 'INPUT_ESTIMATE'].includes(allocation.status) ? 'PARTIAL' : PENDING, poolId: pool.contractId, version: pool.version,
    feeTierPct: round(pool.feeBps / 100), liquidityUsd: round(liveLiquidityUsd), backfillLiquidityUsd: round(pool.liquidityUsd), currentLiquidity: liquidity, tokenTrust: trusted === null ? 'UNRESOLVED' : trusted ? 'TRUSTED' : 'UNTRUSTED',
    tokenRisks: { [pool.tokenA.symbol]: risks[pool.tokenA.symbol], [pool.tokenB.symbol]: risks[pool.tokenB.symbol] }, depeg,
    strategy: { selected, reason: strategyReason, fullRangeNetAprPct: fullApr, managedRangeNetProxyAprPct: managedApr },
    reward: allocation, windows: { d30: w30, d60: w60 }, feeTrend: { feeYield7dPct: round(fee7), feeYield30dWeeklyPct: round(fee30Weekly), ratio: round(trendRatio) },
    liquidityFlow: { h24: lp24h, d7: lp7d, windowEnd: new Date(end * 1000).toISOString(), method: 'Signed token deltas at snapshot prices through the backfill report end; V2 collection events may make flows incomplete' },
    breakEven: { days: PENDING, swapFeesRoundTripPct, priceImpactPct: PENDING, reason: 'Position size, entry/exit hops and executable price impact are unspecified' } };
  let label = 'WAIT', reason = 'Reward or risk data is missing, so a supply verdict is not verified';
  if (trusted === false) { label = 'AVOID'; reason = [pool.tokenA.symbol, pool.tokenB.symbol].filter(s => risks[s]?.trusted === false).map(s => `${s} is untrusted: ${risks[s].reason}`).join('; '); }
  else if (blockedPeg.length) { label = 'AVOID'; reason = blockedPeg.map(([symbol, r]) => `${symbol} is ${r.deviationPct}% from its $1 peg, above the 0.50% block threshold`).join('; '); }
  else if (liquidity?.status === 'LIVE_BALANCES_SNAPSHOT_PRICES' && liquidity.liquidityUsd < 50000) { label = 'AVOID'; reason = 'Current pool balances value below $50,000 at snapshot prices'; }
  else if (lp24h.status === 'ESTIMATE' && lp24h.pctOfCurrentTvl < -25) { label = 'AVOID'; reason = 'Estimated 24-hour liquidity outflow exceeds 25% of current TVL'; }
  else if (w30.netVsHoldPct !== null && w30.netVsHoldPct < 0) { label = 'AVOID'; reason = '30-day net return versus holding the tokens is negative'; }
  else if (liquidity?.status !== 'LIVE_BALANCES_SNAPSHOT_PRICES') reason = 'Current pool liquidity is unresolved';
  else if (unresolvedPeg.length) reason = `${unresolvedPeg.map(([symbol]) => symbol).join(' and ')} peg price is unresolved`;
  else if (selected === 'full-range' && w30.netVsHoldAprPct !== null && w30.netVsHoldAprPct > BENCHMARK_APR && trendRatio !== null && trendRatio >= 0.5 && trusted === true) {
    label = 'SUPPLY'; reason = w30.managedRange?.recenters > 0 && managedApr < fullApr ? 'Full range beats staking; too volatile for a tight range' : 'Full-range net yield beats staking with steady fees';
  } else if (trusted === null) reason = 'Token trust flags are missing, so this pool cannot be recommended';
  else if (selected === 'managed-range') reason = 'Managed-range proxy looks stronger, but its inventory return is unverified';
  else if (trendRatio !== null && trendRatio < 0.5) reason = 'Recent fees are less than half the 30-day pace';
  else if (w30.netVsHoldAprPct !== null && w30.netVsHoldAprPct <= BENCHMARK_APR) reason = '30-day net yield does not beat the staking benchmark';
  return verdict(id, asset, label, reason, readings);
}
function gapRoute(id, asset, reason, extra = {}) { return verdict(id, asset, 'WAIT', reason, { status: PENDING, strategy: { selected: PENDING, reason: 'Pool data is missing' }, windows: { d30: { days: 30, status: PENDING }, d60: { days: 60, status: PENDING } }, breakEven: { days: PENDING }, ...extra }); }
function rank(route) {
  const order = { TOP_PICK: 0, SUPPLY: 1, STAY_PUT: 2, WAIT: 3, AVOID: 4 };
  return [order[route.label], -(route.readings?.windows?.d30?.netVsHoldAprPct ?? -Infinity), route.id];
}
function fmt(x, suffix = '') { return typeof x === 'number' ? `${x.toFixed(2)}${suffix}` : '—'; }
function fmtPeg(readings) { return Object.entries(readings ?? {}).map(([symbol, r]) => `${symbol}: ${r.status === 'UNRESOLVED' ? 'UNRESOLVED' : `${fmt(r.deviationPct, '%')} ${r.status}`}`).join('; ') || '—'; }
function report(routes, input, live, stader, risks, native, hasInputRewards) {
  const top = routes.find(r => r.label === 'TOP_PICK');
  const headline = top ? `TOP_PICK — ${top.asset}: ${top.reason}` : routes.some(r => r.label === 'STAY_PUT') ? 'STAY_PUT — Nothing beats native staking right now.' : 'WAIT — No route qualifies yet; some market evidence remains unresolved.';
  const lines = ['# HubX DeFi routes', '', `Generated: ${ts}`, `Input: ${path.basename(input)}`, '', `## Overall verdict`, '', headline, '',
    '## Ranked routes', '', '| Rank | Route | Strategy | Verdict | Pool liquidity | Stablecoin peg | 30d net APR vs hold | 60d net APR vs hold | V2 managed net proxy APR, 30d | 24h LP flow at backfill end | Reason |', '| ---: | --- | --- | --- | ---: | --- | ---: | ---: | ---: | ---: | --- |'];
  routes.forEach((r, i) => lines.push(`| ${i + 1} | ${r.asset}${r.readings?.version ? ` (${r.readings.version.toUpperCase()})` : ''} | ${r.readings?.strategy?.selected ?? '—'} | ${r.label} | ${typeof r.readings?.currentLiquidity?.liquidityUsd === 'number' ? `$${r.readings.currentLiquidity.liquidityUsd.toLocaleString('en-US', { maximumFractionDigits: 0 })}` : '—'} | ${fmtPeg(r.readings?.depeg)} | ${fmt(r.readings?.windows?.d30?.netVsHoldAprPct, '%')} | ${fmt(r.readings?.windows?.d60?.netVsHoldAprPct, '%')} | ${fmt(r.readings?.windows?.d30?.managedRange?.netWithRewardAndFullRangeIlProxyAprPct, '%')} | ${fmt(r.readings?.liquidityFlow?.h24?.pctOfCurrentTvl, '%')} | ${r.reason} |`));
  lines.push('', `Backfill window ends: ${routes.find(r => r.readings?.liquidityFlow)?.readings.liquidityFlow.windowEnd ?? 'UNVERIFIED'}.`, '', '## Live staking and token trust', '', `Native staking benchmark: **${fmt(native.aprPct, '%')} APR** (${native.status}; ${native.note ?? native.reason}).`, '');
  lines.push(`Stader HBARX: **${stader.hbarPerHbarx ?? 'UNVERIFIED'} HBAR/HBARX** now; realized net APR: 7d **${fmt(stader.realized?.d7?.aprPct, '%')}**, 30d **${fmt(stader.realized?.d30?.aprPct, '%')}**, 60d **${fmt(stader.realized?.d60?.aprPct, '%')}**. Exchange-rate growth already reflects Stader's fee.`, '');
  lines.push('| Token | Trust | Age, days | Top-ten share | Admin | Wipe | Freeze | Pause | Supply | Reason |', '| --- | --- | ---: | ---: | --- | --- | --- | --- | --- | --- |');
  for (const [symbol, r] of Object.entries(risks)) lines.push(`| ${symbol} | ${r.status} | ${r.ageDays ?? '—'} | ${fmt(r.holders?.top10SharePct, '%')} | ${r.keys?.admin ?? '—'} | ${r.keys?.wipe ?? '—'} | ${r.keys?.freeze ?? '—'} | ${r.keys?.pause ?? '—'} | ${r.keys?.supply ?? '—'} | ${r.reason} |`);
  lines.push('', '### Stablecoin issuer key holders', '', '| Token | Key | On-chain holder |', '| --- | --- | --- |');
  for (const [symbol, r] of Object.entries(risks).filter(([, value]) => value.issuerControlledStablecoin)) {
    for (const [name, holder] of Object.entries(r.keyHolders)) {
      if (holder.type === 'NONE') continue;
      const identity = holder.type === 'CONTRACT' ? `${holder.contractId} (${holder.verifiedContract ? 'verified contract' : 'unverified contract'})` : holder.type === 'THRESHOLD_KEY' ? `${holder.requiredSignatures ?? '?'}-signature threshold key; SHA-256 ${holder.sha256}` : `${holder.type}; SHA-256 ${holder.sha256 ?? 'unavailable'}`;
      lines.push(`| ${symbol} | ${name} | ${identity} |`);
    }
  }
  lines.push('', 'Circle USDC threshold keys expose public signer keys, but Mirror Node does not identify the signer account owners. Exact key protobufs are recorded in `routes.json`.');
  lines.push('', 'HBAR in LP pools is the WHBAR HTS token `0.0.1456986`; native HBAR staking uses the network reward rate. WHBAR and HBARX mint keys are held by verified deposit-backed protocol contracts. WHBAR, USDC, and USDT0 skip concentration for their wrapper or issuer models. Stablecoin peg deviations use the backfill pool USD price against $1; 0.30% is a warning and 0.50% blocks. Current pool liquidity uses live Mirror Node balances valued at backfill snapshot prices.');
  lines.push('', '## Data gaps', '');
  const gaps = [
    native.status === 'LIVE' ? 'Native APR is the best observed eligible-node rate; a client staking to another node may earn less.' : `Native staking uses the ${BENCHMARK_APR}% spec fallback: ${native.reason}.`,
    stader.realized?.d30?.status === 'LIVE' ? 'Stader historical exchange-rate APR is observed after its fee; future returns remain unknown. Entry is a direct mint and exit is a free 24h unstake; a DEX sale is an optional alternative.' : `Stader realized APR remains unavailable: ${stader.reason ?? stader.realized?.d30?.reason}.`,
    !hasInputRewards && path.basename(input) === 'market-backfill-v2.json' ? 'The supplied V2 backfill has no rewards section; pool rewards came from the live LARI epoch when available.' : null,
    live.status === 'LIVE' ? 'LARI is a projected current-epoch allocation; position eligibility, accrued claims, historical rewards and payout are unverified.' : `LARI: ${live.reason}.`,
    ...Object.entries(risks).filter(([, r]) => r.status === 'UNRESOLVED').map(([symbol, r]) => `${symbol} trust is unresolved: ${r.reason}.`),
    'Position size, execution path and V2 depth are missing; price impact and break-even days are PENDING_DATA.',
    'Exact V2 time in range and concentrated-liquidity inventory P&L are unavailable from swap events; the report includes an observed-swap share and a full-range IL proxy.',
    'LP flow uses backfill events through the report end and token deltas at snapshot prices; V2 burn and collection accounting may be incomplete.',
    'Current pool balances use live Mirror Node reads but backfill token prices, so the current dollar valuation can differ from an executable quote.',
    'Stablecoin depeg checks use the backfill pool snapshot USD prices, not a live executable quote; refresh the backfill to assess a later peg.',
    'Contract holders below the 0.1% supply scan threshold are not subtracted from the concentration denominator; each reported top-ten account was checked on Mirror Node.',
    ...routes.filter(r => r.readings?.currentLiquidity?.status === 'UNRESOLVED').map(r => `${r.asset} current liquidity is unresolved: ${r.readings.currentLiquidity.reason}.`),
    'Vaults and any future pools absent from the supplied backfill still need historical returns, liquidity and trust evidence.'
  ];
  for (const g of gaps) if (g) lines.push(`- ${g}`);
  for (const r of routes) if (r.readings?.reward?.status === PENDING) lines.push(`- ${r.asset}: ${r.readings.reward.reason}.`);
  lines.push('', '## Sources', '',
    `- [SaucerSwap current LARI epoch](${REWARDS_URL})`,
    `- [Hedera Mirror Node Stader stake manager](${MIRROR_URL}/contracts/${STADER_CONTRACT})`,
    `- [Hedera Mirror Node WHBAR token](${MIRROR_URL}/tokens/0.0.1456986)`,
    `- [Hedera Mirror Node network staking](${MIRROR_URL}/network/stake)`,
    '- [Circle native USDC on Hedera](https://www.circle.com/multi-chain-usdc/hedera)',
    '- [USDT0 Hedera deployments](https://docs.usdt0.to/technical-documentation/deployments)',
    '- [Stader Hedera staking audit](https://www.staderlabs.com/docs/Halborn/StaderLabs_Hedera_Stader_Protocol_v3_Smart_Contract_Security_Audit%20final%20.pdf)',
    '- [DefiLlama Hedera Stader adapter](https://github.com/DefiLlama/dimension-adapters/blob/master/fees/stader.ts)',
    '- [Bonzo published treasury and reward accounts](https://docs.bonzo.finance/hub/transparency/accounts-and-contracts)',
    '- Local input: the supplied market-backfill JSON; route mechanics and static rates: Hedera_Yield_Routes_Research.md.', '');
  lines.push('## Method', '', 'LP fees and LARI APR use live Mirror Node pool balances valued at backfill snapshot prices as the TVL denominator; the REST-derived backfill liquidity is shown for comparison only. Full-range IL uses the first and last 10 swap-price medians. The V2 managed range starts at ±20%; it recenters when a swap reaches ±16%, charges one pool-tier swap fee on half the position, and earns fees only on observed in-range swaps. Rewards use the current LARI epoch only. No transactions or wallet calls are made.', '');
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
  const [live, stader, risks, native, liquidity] = await Promise.all([liveRewards(), staderRate(), tokenRisks(data), nativeStakingRate(), poolLiquidities(data)]);
  BENCHMARK_APR = native.aprPct;
  const hbarRisk = risks.HBAR;
  const hbarxRisk = risks.HBARX;
  const stader30 = stader.realized?.d30;
  const stader60 = stader.realized?.d60;
  const staderApr = stader30?.status === 'LIVE' ? stader30.aprPct : STADER_FALLBACK_APR;
  const staderRealized = stader30?.status === 'LIVE';
  const staderBeatsNative = staderRealized && stader30.aprPct > BENCHMARK_APR;
  const staderLabel = hbarxRisk?.trusted === false ? 'AVOID' : hbarxRisk?.trusted === true && staderBeatsNative ? 'SUPPLY' : 'WAIT';
  const staderReason = hbarxRisk?.trusted === false ? `HBARX is untrusted: ${hbarxRisk.reason}` : hbarxRisk?.trusted === null ? 'HBARX token trust is unresolved' : staderBeatsNative ? `better staking: ${stader30.aprPct.toFixed(2)}% vs ${BENCHMARK_APR.toFixed(2)}% native; 24h unstake` : staderRealized ? 'Realized HBARX APR does not beat native staking' : 'HBARX realized APR is unresolved';
  const routes = [
    verdict('native-hbar-staking', 'HBAR', 'WAIT', 'Native staking is the live network benchmark', { status: native.status, aprPct: BENCHMARK_APR, source: native.source, rate: native, tokenRisk: { status: 'NATIVE_ASSET', reason: 'Native HBAR has no HTS token keys' }, windows: { d30: { days: 30, aprPct: BENCHMARK_APR, yieldPct: round(BENCHMARK_APR * 30 / 365) }, d60: { days: 60, aprPct: BENCHMARK_APR, yieldPct: round(BENCHMARK_APR * 60 / 365) } }, breakEven: { days: PENDING, reason: 'Network transaction fee is unknown' } }),
    verdict('stader-hbarx', 'HBARX', staderLabel, staderReason, { status: stader30?.status === 'LIVE' ? 'LIVE_PARTIAL' : UNVERIFIED, tokenId: '0.0.834116', tokenRisk: hbarxRisk, exchangeRate: stader, aprPct: staderApr, fallbackAprPct: STADER_FALLBACK_APR, protocolRewardFeePct: 10, exitWaitHours: 24, entry: { method: 'direct mint', swapFeePct: 0, priceImpactPct: 0 }, exit: { method: '24h unstake', costPct: 0, dexSale: 'optional alternative' }, windows: { d7: stader.realized?.d7 ?? { status: UNVERIFIED }, d30: stader30?.status === 'LIVE' ? { ...stader30, days: 30, netVsHoldPct: stader30.yieldPct, netVsHoldAprPct: stader30.aprPct } : { days: 30, estimatedYieldPct: round(STADER_FALLBACK_APR * 30 / 365), status: UNVERIFIED }, d60: stader60?.status === 'LIVE' ? { ...stader60, days: 60, netVsHoldPct: stader60.yieldPct, netVsHoldAprPct: stader60.aprPct } : { days: 60, estimatedYieldPct: round(STADER_FALLBACK_APR * 60 / 365), status: UNVERIFIED } }, breakEven: { days: PENDING, entrySwap: 'none', reason: 'No entry swap: direct mint has no swap fee or price impact and 24h unstake is free' } })
  ];
  for (const pool of data.pools) routes.push(poolRoute(pool, data, live, prices, end, risks, liquidity[pool.contractId]));
  const names = new Set(data.pools.filter(p => p.version?.toLowerCase() === 'v2').map(p => [p.tokenA.symbol, p.tokenB.symbol].sort().join('/').toUpperCase()));
  for (const [id, a, b] of [['hbar-usdc-v2', 'HBAR', 'USDC'], ['hbar-sauce-v2', 'HBAR', 'SAUCE'], ['usdc-usdt0-v2', 'USDC', 'USDT0']]) {
    if (!names.has([a, b].sort().join('/').toUpperCase())) routes.push(gapRoute(id, `${a}/${b}`, 'Pool backfill is missing', { reward: live.status === 'LIVE' ? 'Allocation may exist but pool TVL and history are missing' : UNVERIFIED }));
  }
  routes.push(verdict('xsauce', 'xSAUCE', risks.SAUCE?.trusted === false ? 'AVOID' : 'WAIT', risks.SAUCE?.trusted === false ? `SAUCE is untrusted: ${risks.SAUCE.reason}` : 'Estimated xSAUCE return is unverified and has SAUCE price risk', { status: UNVERIFIED, tokenId: '0.0.1460200', tokenRisk: risks.SAUCE, aprPct: XSAUCE_APR, windows: { d30: { days: 30, estimatedYieldPct: round(XSAUCE_APR * 30 / 365), status: UNVERIFIED }, d60: { days: 60, estimatedYieldPct: round(XSAUCE_APR * 60 / 365), status: UNVERIFIED } }, breakEven: { days: PENDING, reason: 'Entry asset and network cost are unknown' } }));
  routes.push(gapRoute('ichi-vaults', 'ICHI vaults', 'Unverified returns'));
  routes.push(gapRoute('bonzo-vaults', 'Bonzo Vaults', 'Unverified returns'));
  const excluded = { status: 'EXCLUDED', windows: { d30: { days: 30, status: PENDING }, d60: { days: 60, status: PENDING } }, breakEven: { days: PENDING } };
  routes.push(verdict('bonzo-lend', 'Bonzo Lend', 'AVOID', 'Exploited July 11 2026 in a $9.05 million oracle attack', excluded));
  routes.push(verdict('hliquity', 'HLiquity', 'AVOID', 'Allowance-draining warning; excluded', excluded));
  routes.push(verdict('looping', 'HBARX looping', 'AVOID', 'No safe lending market on Hedera', excluded));
  const supplied = routes.filter(r => r.label === 'SUPPLY').sort((a, b) => b.readings.windows.d30.netVsHoldAprPct - a.readings.windows.d30.netVsHoldAprPct);
  if (supplied.length) { supplied[0].label = 'TOP_PICK'; supplied[0].reason = `Top pick: ${supplied[0].reason.toLowerCase()}`; }
  else {
    const complete = data.pools.every(p => {
      const r = routes.find(x => x.id === `lp-${p.contractId}`);
      return r?.readings.tokenTrust !== 'UNRESOLVED' && (r.label === 'AVOID' || r.readings.windows.d30.netVsHoldAprPct !== null);
    }) && !routes.some(r => r.readings.status === PENDING && r.id.endsWith('-v2')) && native.status === 'LIVE';
    if (complete) { routes[0].label = 'STAY_PUT'; routes[0].reason = 'Nothing beats native staking right now'; }
    else routes[0].reason = 'No route qualifies yet; some market evidence remains unresolved';
  }
  routes.sort((a, b) => { const x = rank(a), y = rank(b); return x[0] - y[0] || x[1] - y[1] || x[2].localeCompare(y[2]); });
  // Action layer: what to actually do (instructions + read-only quotes). Never
  // changes a verdict, maths, or threshold; a failed quote degrades to quote:null.
  const actionCtx = { data, stader, benchmarkApr: BENCHMARK_APR };
  const quoteFailures = await applyActions(routes, actionCtx);
  if (quoteFailures.length) console.log(`Action quote failures (${quoteFailures.length}): ${quoteFailures.map(f => `${f.route} ${f.quote}: ${f.error}`).join(' | ')}`);
  fs.mkdirSync(outDir, { recursive: true });
  fs.writeFileSync(path.join(outDir, 'routes.json'), JSON.stringify(routes, null, 2) + '\n');
  fs.writeFileSync(path.join(outDir, 'REPORT.md'), report(routes, input, live, stader, risks, native, data.rewards !== undefined) + '\n' + actionSection(routes) + '\n');
  console.log(`Wrote ${routes.length} routes to ${outDir}`);
}
main().catch(e => { console.error(e.message); process.exitCode = 1; });
