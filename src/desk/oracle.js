export const ORACLE_GATES = { warnPct: 0.5, blockPct: 2 };

let cache = null;

/**
 * HBAR/USD reference price for the Bonzo-style divergence gate.
 * Preferred source: Pyth Hermes when a feed ID is configured via
 * HUBX_PYTH_HBAR_FEED_ID. Fallbacks are labeled reference tickers
 * (Coinbase, CoinGecko, Binance) — never silently presented as Pyth.
 * Results are cached for 60s; failures are never cached.
 */
export async function readHbarUsdOracle({ feedId = process.env.HUBX_PYTH_HBAR_FEED_ID, fetchImpl = fetch, useCache = true } = {}) {
  if (useCache && cache && Date.now() - cache.at < 60000) return cache.value;

  const errors = [];
  const attempts = [];
  if (feedId) {
    attempts.push({
      source: `pyth-hermes:${feedId}`,
      url: () => {
        const url = new URL('https://hermes.pyth.network/v2/updates/price/latest');
        url.searchParams.append('ids[]', feedId);
        url.searchParams.set('parsed', 'true');
        return url;
      },
      parse: async (response) => {
        const body = await response.json();
        const price = body.parsed?.[0]?.price;
        return {
          priceUsd: Number(price.price) * 10 ** Number(price.expo),
          publishTimeUnixSeconds: price.publish_time ?? null,
        };
      },
    });
  }
  attempts.push(
    {
      source: 'coinbase-reference:HBAR-USD',
      url: () => 'https://api.exchange.coinbase.com/products/HBAR-USD/ticker',
      parse: async (response) => ({ priceUsd: Number((await response.json()).price), publishTimeUnixSeconds: null }),
    },
    {
      source: 'coingecko-reference:hedera-hashgraph',
      url: () => 'https://api.coingecko.com/api/v3/simple/price?ids=hedera-hashgraph&vs_currencies=usd',
      parse: async (response) => ({ priceUsd: Number((await response.json())['hedera-hashgraph'].usd), publishTimeUnixSeconds: null }),
    },
    {
      source: 'binance-reference:HBARUSDT',
      url: () => 'https://api.binance.com/api/v3/ticker/price?symbol=HBARUSDT',
      parse: async (response) => ({ priceUsd: Number((await response.json()).price), publishTimeUnixSeconds: null }),
    },
  );

  for (const attempt of attempts) {
    try {
      const response = await fetchImpl(attempt.url(), { signal: AbortSignal.timeout(10000) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const parsed = await attempt.parse(response);
      if (!Number.isFinite(parsed.priceUsd) || parsed.priceUsd <= 0) throw new Error('price unavailable');
      const value = { status: 'OK', source: attempt.source, priceUsd: parsed.priceUsd, publishTimeUnixSeconds: parsed.publishTimeUnixSeconds };
      if (useCache) cache = { at: Date.now(), value };
      return value;
    } catch (error) {
      errors.push(`${attempt.source.split(':')[0]}: ${error.message}`);
    }
  }
  return { status: 'UNRESOLVED', source: 'none', priceUsd: null, publishTimeUnixSeconds: null, reason: errors.join('; ') };
}

/**
 * Compare the pool's snapshot HBAR price against the oracle reference.
 * WARN at ≥0.50% divergence, BLOCK at ≥2% — the Bonzo-exploit shape:
 * a manipulated pool price that disagrees with the outside market.
 */
export function oracleCheck({ poolHbarUsd, oracle, gates = ORACLE_GATES, poolPriceSource = 'snapshot' }) {
  const base = {
    warnAtPct: gates.warnPct,
    blockAtPct: gates.blockPct,
    poolPriceUsd: poolHbarUsd ?? null,
    poolPriceSource,
    oraclePriceUsd: oracle?.priceUsd ?? null,
    oracleSource: oracle?.source ?? 'none',
    note: 'Bonzo-style oracle divergence gate (warn ≥0.50%, block ≥2%)',
  };
  if (!(poolHbarUsd > 0) || oracle?.status !== 'OK') {
    return { ...base, status: 'UNRESOLVED', divergencePct: null };
  }
  const divergencePct = Number((Math.abs(poolHbarUsd - oracle.priceUsd) / oracle.priceUsd * 100).toFixed(4));
  const status = divergencePct >= gates.blockPct ? 'BLOCK' : divergencePct >= gates.warnPct ? 'WARN' : 'OK';
  return { ...base, status, divergencePct };
}

let poolPriceCache = null;

/**
 * Live HBAR price from SaucerSwap's WHBAR/USDC v2 pool metadata — the AMM
 * side of the divergence comparison. Falls back to null (caller then uses
 * the verdict snapshot price). Cached 60s.
 */
export async function readLivePoolHbarUsd({ fetchImpl = fetch, useCache = true } = {}) {
  if (useCache && poolPriceCache && Date.now() - poolPriceCache.at < 60000) return poolPriceCache.value;
  const response = await fetchImpl('https://api.saucerswap.finance/v2/pools', { signal: AbortSignal.timeout(10000) });
  if (!response.ok) throw new Error(`SaucerSwap pools HTTP ${response.status}`);
  const pools = await response.json();
  const pool = pools.find((entry) => [entry.tokenA?.id, entry.tokenB?.id].includes('0.0.1456986')
    && [entry.tokenA?.id, entry.tokenB?.id].includes('0.0.456858'));
  const token = pool?.tokenA?.id === '0.0.1456986' ? pool.tokenA : pool?.tokenB;
  const price = Number(token?.priceUsd);
  if (!pool || !Number.isFinite(price) || price <= 0) throw new Error('WHBAR/USDC pool price unavailable');
  if (useCache) poolPriceCache = { at: Date.now(), value: price };
  return price;
}

/** Extract the HBAR leg snapshot price from saved verdict readings. */
export function poolHbarUsdFromRoute(route) {
  const assets = route?.readings?.currentLiquidity?.assets ?? [];
  const hbar = assets.find((asset) => asset.symbol === 'HBAR' || asset.symbol === 'WHBAR');
  return hbar?.priceUsd ?? null;
}


let comparisonSources;

export async function readHbarUsdComparison(route) {
  comparisonSources ??= Promise.all([
    readHbarUsdOracle().catch(() => ({ status: 'UNRESOLVED', source: 'none', priceUsd: null })),
    readLivePoolHbarUsd().catch(() => null),
  ]).finally(() => { comparisonSources = undefined; });

  const [oracle, livePoolHbarUsd] = await comparisonSources;
  return oracleCheck({
    poolHbarUsd: livePoolHbarUsd ?? poolHbarUsdFromRoute(route),
    oracle,
    poolPriceSource: livePoolHbarUsd ? 'saucerswap-live:WHBAR/USDC-v2' : route ? 'verdict-snapshot' : 'none',
  });
}
