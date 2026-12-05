import { getJson, getMarketNetwork, readV2Pools } from './snapshot.js';
import { readMarketBackfill } from './backfill.js';

const DAY = 86400;
const HBAR_USDC_POOL = '0.0.3964804';
const WHBAR = '0.0.1456986';
const SAUCE = '0.0.731861';
const USDC = '0.0.456858';

function hasPair(pool, a, b) {
  return [pool.tokenA.id, pool.tokenB.id].includes(a) && [pool.tokenA.id, pool.tokenB.id].includes(b);
}

function allocation(epoch, totals, pool, currency) {
  if (pool.version !== 'v2') return null;
  const weights = epoch.inputsJson.pools.filter((entry) => entry.contractId === pool.contractId && entry.currency === currency);
  if (weights.length > 1) throw new Error(`Duplicate ${currency} reward weights for ${pool.contractId}`);
  const weight = weights[0]?.weight ?? 0;
  if (!Number.isFinite(weight) || weight < 0 || weight > 100) {
    throw new Error(`Invalid ${currency} reward weight for ${pool.contractId}`);
  }
  const decimals = currency === 'SAUCE' ? 6 : 8;
  return Number((totals[currency] * weight / 100).toFixed(decimals));
}

function currentRewards(epochs, pools, now) {
  if (!Array.isArray(epochs)) throw new Error('Expected a LARI epoch list');
  const active = epochs.filter((entry) => entry.startTimestamp <= now && now < entry.endTimestamp);
  if (active.length !== 1) throw new Error('Could not identify a single current LARI epoch by UTC dates');
  const [epoch] = active;
  const totals = epoch.inputsJson?.rewards;
  if (!Array.isArray(epoch.inputsJson?.pools) || ['SAUCE', 'HBAR'].some((ticker) => !Number.isFinite(totals?.[ticker]) || totals[ticker] < 0)) {
    throw new Error('The current LARI epoch is missing its reward allocation inputs');
  }
  return {
    source: 'https://api.saucerswap.finance/v2/rewards',
    asOf: new Date(now * 1000).toISOString(),
    epochNumber: epoch.epochNumber,
    epochStart: new Date(epoch.startTimestamp * 1000).toISOString(),
    epochEnd: new Date(epoch.endTimestamp * 1000).toISOString(),
    pools: Object.fromEntries(pools.map((pool) => [pool.contractId, {
      SAUCE: allocation(epoch, totals, pool, 'SAUCE'),
      HBAR: allocation(epoch, totals, pool, 'HBAR'),
    }])),
  };
}

export async function extendMarketBackfill(base, {
  fetchImpl = fetch,
  now = Math.floor(Date.now() / 1000),
  onPools,
  onSegment,
  onPoolDay,
  checkpoint,
} = {}) {
  const report60 = base.reports?.last60Days;
  const report30 = base.reports?.last30Days;
  const end = report60?.toUnixSecondsExclusive;
  if (base.network !== 'mainnet' || !Array.isArray(base.pools) || !Array.isArray(report60?.pools)
    || !Array.isArray(report30?.pools) || !Number.isSafeInteger(end)
    || end - report60.fromUnixSeconds !== 60 * DAY
    || end !== report30.toUnixSecondsExclusive || end - report30.fromUnixSeconds !== 30 * DAY) {
    throw new Error('Use the original 60-day mainnet market-backfill.json');
  }
  const v2 = await readV2Pools('mainnet', fetchImpl);
  const hbarUsdc = v2.find((pool) => pool.contractId === HBAR_USDC_POOL && hasPair(pool, WHBAR, USDC));
  const hbarSauce = v2.filter((pool) => hasPair(pool, WHBAR, SAUCE))
    .sort((a, b) => (b.liquidityUsd ?? -1) - (a.liquidityUsd ?? -1) || a.id - b.id)[0];
  if (!hbarUsdc || !hbarSauce) throw new Error('Could not resolve both requested SaucerSwap V2 pools');
  onPools?.({ hbarUsdc: hbarUsdc.contractId, hbarSauce: hbarSauce.contractId });

  const existingIds = new Set(base.pools.map(({ contractId }) => contractId));
  const additions = [hbarUsdc, hbarSauce].filter(({ contractId }) => !existingIds.has(contractId));
  const { saucerSwap } = getMarketNetwork('mainnet');
  const [history, epochs] = await Promise.all([
    readMarketBackfill({
      network: 'mainnet', selectedPools: additions, endUnixSeconds: end, fetchImpl, onSegment, onPoolDay, checkpoint,
    }),
    getJson(new URL('/v2/rewards', saucerSwap), fetchImpl),
  ]);
  const pools = [...base.pools, ...history.pools];

  return {
    ...base,
    pools,
    reports: {
      ...base.reports,
      last60Days: { ...report60, pools: [...report60.pools, ...history.reports.last60Days.pools] },
      last30Days: { ...report30, pools: [...report30.pools, ...history.reports.last30Days.pools] },
    },
    rewards: currentRewards(epochs, pools, now),
  };
}
