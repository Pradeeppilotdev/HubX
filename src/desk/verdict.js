import { readFile } from 'node:fs/promises';

const POOL_VERDICTS = new Set(['TOP_PICK', 'SUPPLY', 'WAIT', 'AVOID']);
const DEFAULT_VERDICTS = new URL('../../routes/out/routes.json', import.meta.url);

export async function readPoolVerdict(poolId, { path = DEFAULT_VERDICTS } = {}) {
  const routes = JSON.parse(await readFile(path, 'utf8'));
  if (!Array.isArray(routes)) throw new Error('Expected a HubX routes array');
  const route = routes.find(entry => entry?.id === `lp-${poolId}`);
  if (!route) return null;
  if (route.lane !== 'route' || route.chain !== 'hedera'
    || route.readings?.poolId !== poolId || !POOL_VERDICTS.has(route.label)
    || typeof route.reason !== 'string' || !route.reason || !Number.isFinite(Date.parse(route.ts))) {
    throw new Error('Invalid HubX pool verdict');
  }
  return route;
}
