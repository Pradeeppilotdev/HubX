import { decodePoolLog } from './events.js';

const NETWORKS = {
  mainnet: {
    saucerSwap: 'https://api.saucerswap.finance',
    mirror: 'https://mainnet-public.mirrornode.hedera.com',
    tokens: ['0.0.731861', '0.0.3716059', '0.0.7893707', '0.0.8279134', '0.0.834116'],
  },
  testnet: {
    saucerSwap: 'https://test-api.saucerswap.finance',
    mirror: 'https://testnet.mirrornode.hedera.com',
    tokens: ['0.0.1183558', '0.0.15058'],
  },
};
const ENTITY_ID = /^\d+\.\d+\.\d+$/;

export function getMarketNetwork(network) {
  if (!Object.hasOwn(NETWORKS, network)) throw new Error('Network must be mainnet or testnet');
  return NETWORKS[network];
}

async function getJson(url, fetchImpl) {
  const response = await fetchImpl(url, {
    headers: { accept: 'application/json' },
    signal: AbortSignal.timeout(12_000),
  }).catch((error) => {
    const reason = error.cause?.code ?? error.message;
    throw new Error(`Could not reach ${url.host}${url.pathname} (${reason})`, { cause: error });
  });
  if (!response.ok) throw new Error(`${url.host}${url.pathname} returned HTTP ${response.status}`);
  return response.json();
}

function list(value, source) {
  if (!Array.isArray(value)) throw new Error(`Expected an array from ${source}`);
  return value;
}

function normalizeToken(token) {
  const priceUsd = Number(token.priceUsd);
  return {
    id: token.id,
    symbol: token.symbol,
    decimals: token.decimals,
    priceUsd: Number.isFinite(priceUsd) && priceUsd > 0 ? priceUsd : null,
  };
}

function inventoryUsd(amount, token) {
  if (!/^\d+$/.test(amount) || token.priceUsd === null) return null;
  return (Number(amount) / 10 ** token.decimals) * token.priceUsd;
}

function normalizePool(row, version) {
  const tokenA = normalizeToken(row.tokenA);
  const tokenB = normalizeToken(row.tokenB);
  const amountA = version === 'v1' ? row.tokenReserveA : row.amountA;
  const amountB = version === 'v1' ? row.tokenReserveB : row.amountB;
  const valueA = inventoryUsd(amountA, tokenA);
  const valueB = inventoryUsd(amountB, tokenB);

  return {
    venue: 'SaucerSwap',
    version,
    id: row.id,
    contractId: row.contractId,
    tokenA,
    tokenB,
    amountA,
    amountB,
    feeBps: version === 'v1' ? 30 : row.fee / 100,
    liquidityUsd: valueA === null || valueB === null ? null : valueA + valueB,
  };
}

export async function readPoolEvents(pool, mirror, from, to, maxPages, fetchImpl) {
  const path = `/api/v1/contracts/${pool.contractId}/results/logs`;
  const first = new URL(path, mirror);
  first.searchParams.append('timestamp', `gte:${from}.000000000`);
  first.searchParams.append('timestamp', `lt:${to}.000000000`);
  first.searchParams.set('order', 'desc');
  first.searchParams.set('limit', '100');

  const events = new Map();
  const visited = new Set();
  let next = first;
  while (next && visited.size < maxPages) {
    if (next.origin !== first.origin || next.pathname !== path || visited.has(next.href)) {
      throw new Error(`Unexpected pagination link for pool ${pool.contractId}`);
    }
    visited.add(next.href);
    const page = await getJson(next, fetchImpl);
    for (const log of list(page.logs, 'Hedera Mirror Node logs')) {
      const event = decodePoolLog(pool, log);
      if (event) events.set(`${log.timestamp}/${log.index}`, event);
    }
    next = page.links?.next ? new URL(page.links.next, first) : null;
  }

  return {
    ...pool,
    eventPages: visited.size,
    eventWindowComplete: next === null,
    events: [...events.values()].sort((a, b) => a.timestamp.localeCompare(b.timestamp) || a.logIndex - b.logIndex),
  };
}

export async function readCandles(tokenId, api, from, to, interval, fetchImpl) {
  const url = new URL(`/tokens/prices/${tokenId}`, api);
  url.search = new URLSearchParams({ from, to, interval });
  return list(await getJson(url, fetchImpl), 'SaucerSwap candle history')
    .filter((candle) => candle.timestampSeconds <= to)
    .sort((a, b) => a.timestampSeconds - b.timestampSeconds);
}

async function readToken(token, config, from, to, fetchImpl) {
  const metadata = new URL(`/api/v1/tokens/${token.id}`, config.mirror);
  const [candles, details] = await Promise.all([
    readCandles(token.id, config.saucerSwap, from, to, 'FIVEMIN', fetchImpl),
    getJson(metadata, fetchImpl),
  ]);
  const totalSupply = details.total_supply ?? null;
  return {
    ...token,
    totalSupply,
    totalSupplyValueUsd: inventoryUsd(totalSupply, token),
    candles,
  };
}

/** Select one representative pool per watched asset and deduplicate shared pools. */
export async function readMarketPools(network, tokenIds, fetchImpl) {
  const config = getMarketNetwork(network);
  const watchlist = [...new Set(tokenIds ?? config.tokens)];
  if (watchlist.length < 1 || watchlist.length > 10 || watchlist.some((id) => !ENTITY_ID.test(id))) {
    throw new Error('Provide 1–10 Hedera token IDs, for example 0.0.731861');
  }
  const [v1, v2] = await Promise.all([
    getJson(new URL('/pools', config.saucerSwap), fetchImpl),
    getJson(new URL('/v2/pools', config.saucerSwap), fetchImpl),
  ]);
  const candidates = [
    ...list(v1, 'SaucerSwap V1 pools').map((row) => normalizePool(row, 'v1')),
    ...list(v2, 'SaucerSwap V2 pools').map((row) => normalizePool(row, 'v2')),
  ].sort((a, b) => (b.liquidityUsd ?? -1) - (a.liquidityUsd ?? -1));

  const poolById = new Map();
  const tokens = [];
  for (const id of watchlist) {
    const pool = candidates.find((candidate) => candidate.tokenA.id === id || candidate.tokenB.id === id);
    if (!pool) throw new Error(`No SaucerSwap pool found for ${id} on ${network}`);
    poolById.set(pool.contractId, pool);
    const token = pool.tokenA.id === id ? pool.tokenA : pool.tokenB;
    tokens.push({ ...token, poolContractId: pool.contractId });
  }

  return { tokens, pools: [...poolById.values()] };
}

export async function readMarketSnapshot({
  network = 'mainnet',
  tokenIds,
  lookbackHours = 24,
  maxPages = 12,
  now = Date.now(),
  fetchImpl = fetch,
} = {}) {
  if (!Number.isInteger(lookbackHours) || lookbackHours < 1 || lookbackHours > 24) {
    throw new Error('Lookback must be a whole number of hours between 1 and 24');
  }
  if (!Number.isInteger(maxPages) || maxPages < 1 || maxPages > 50) {
    throw new Error('The page limit must be a whole number between 1 and 50');
  }

  const config = getMarketNetwork(network);
  const to = Math.floor(now / 1000);
  const from = to - lookbackHours * 3600;
  const { tokens, pools } = await readMarketPools(network, tokenIds, fetchImpl);
  const [tokenSnapshots, poolSnapshots] = await Promise.all([
    Promise.all(tokens.map((token) => readToken(token, config, from, to, fetchImpl))),
    Promise.all(pools.map((pool) => readPoolEvents(pool, config.mirror, from, to, maxPages, fetchImpl))),
  ]);
  return {
    network,
    asOf: new Date(to * 1000).toISOString(),
    eventWindow: { fromUnixSeconds: from, toUnixSecondsExclusive: to },
    tokens: tokenSnapshots,
    pools: poolSnapshots,
  };
}

/** Get the transaction payer when a signal needs trader identity. */
export async function readTransactionPayer(timestamp, { network = 'mainnet', fetchImpl = fetch } = {}) {
  const { mirror } = getMarketNetwork(network);
  if (!/^\d+\.\d{9}$/.test(timestamp)) throw new Error('Expected a Hedera consensus timestamp');
  const url = new URL('/api/v1/transactions', mirror);
  url.searchParams.set('timestamp', `eq:${timestamp}`);
  const result = await getJson(url, fetchImpl);
  const transaction = list(result.transactions, 'Hedera Mirror Node transactions')
    .find((row) => row.consensus_timestamp === timestamp);
  return transaction?.transaction_id?.split('-')[0] ?? null;
}
