import { readFile } from 'node:fs/promises';

const POOL_VERDICTS = new Set(['TOP_PICK', 'SUPPLY', 'WAIT', 'AVOID']);
const DEFAULT_VERDICTS = new URL('../../routes/out/routes.json', import.meta.url);

async function readRoutes(path) {
  const routes = JSON.parse(await readFile(path, 'utf8'));
  if (!Array.isArray(routes)) throw new Error('Expected a HubX routes array');
  return routes;
}

function validatePoolVerdict(route, poolId) {
  if (route.lane !== 'route' || route.chain !== 'hedera'
    || route.readings?.poolId !== poolId || !POOL_VERDICTS.has(route.label)
    || typeof route.reason !== 'string' || !route.reason || !Number.isFinite(Date.parse(route.ts))) {
    throw new Error('Invalid HubX pool verdict');
  }
}

export async function readPoolVerdict(poolId, { path = DEFAULT_VERDICTS } = {}) {
  const routes = await readRoutes(path);
  const route = routes.find(entry => entry?.id === `lp-${poolId}`);
  if (!route) return null;
  validatePoolVerdict(route, poolId);
  return route;
}

export async function readPoolSummaries({ path = DEFAULT_VERDICTS } = {}) {
  const routes = await readRoutes(path);
  return routes.filter(route => typeof route?.id === 'string' && route.id.startsWith('lp-'))
    .map(route => {
      const poolId = route.id.slice(3);
      validatePoolVerdict(route, poolId);
      const { windows, currentLiquidity, version } = route.readings;
      return {
        poolId,
        pair: route.asset,
        version,
        verdict: route.label,
        reason: route.reason,
        scoredAt: route.ts,
        windowEnd: windows?.d60?.end ?? null,
        apr30: windows?.d30?.netVsHoldAprPct ?? null,
        apr60: windows?.d60?.netVsHoldAprPct ?? null,
        liquidityUsd: currentLiquidity?.liquidityUsd ?? null,
      };
    });
}
