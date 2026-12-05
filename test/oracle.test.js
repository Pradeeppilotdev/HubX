import assert from 'node:assert/strict';
import { describe, test } from 'node:test';
import { oracleCheck, poolHbarUsdFromRoute, readHbarUsdOracle, readLivePoolHbarUsd } from '../src/desk/oracle.js';

describe('oracleCheck', () => {
  const oracle = { status: 'OK', source: 'binance-reference:HBARUSDT', priceUsd: 0.045 };

  test('warns at 0.50% and blocks at 2% divergence (Bonzo-shape)', () => {
    assert.equal(oracleCheck({ poolHbarUsd: 0.0452, oracle }).status, 'OK');
    assert.equal(oracleCheck({ poolHbarUsd: 0.0453, oracle }).status, 'WARN');
    assert.equal(oracleCheck({ poolHbarUsd: 0.046, oracle }).status, 'BLOCK');
    assert.equal(oracleCheck({ poolHbarUsd: null, oracle }).status, 'UNRESOLVED');
    assert.equal(oracleCheck({ poolHbarUsd: 0.045, oracle: { status: 'UNRESOLVED', priceUsd: null } }).status, 'UNRESOLVED');
  });

  test('extracts the HBAR leg price from verdict readings', () => {
    const route = { readings: { currentLiquidity: { assets: [{ symbol: 'SAUCE', priceUsd: 0.007 }, { symbol: 'HBAR', priceUsd: 0.0441 }] } } };
    assert.equal(poolHbarUsdFromRoute(route), 0.0441);
    assert.equal(poolHbarUsdFromRoute(null), null);
  });
});

describe('readLivePoolHbarUsd', () => {
  test('reads WHBAR price from the WHBAR/USDC v2 pool row', async () => {
    const pools = [
      { tokenA: { id: '0.0.731861', priceUsd: 0.007 }, tokenB: { id: '0.0.1456986', priceUsd: 0.04 } },
      { tokenA: { id: '0.0.1456986', priceUsd: 0.04501 }, tokenB: { id: '0.0.456858', priceUsd: 1 } },
    ];
    const price = await readLivePoolHbarUsd({ useCache: false, fetchImpl: async () => Response.json(pools) });
    assert.equal(price, 0.04501);
  });
});

describe('readHbarUsdOracle', () => {
  test('prefers Pyth when a feed id is configured', async () => {
    const out = await readHbarUsdOracle({
      feedId: '0xfeed',
      fetchImpl: async () => Response.json({ parsed: [{ price: { price: '4496000', expo: -8, publish_time: 1796400000 } }] }),
    });
    assert.equal(out.status, 'OK');
    assert.ok(out.source.startsWith('pyth-hermes:'));
    assert.ok(Math.abs(out.priceUsd - 0.04496) < 1e-9);
  });

  test('falls back through reference tickers in order', async () => {
    const out = await readHbarUsdOracle({
      feedId: null,
      useCache: false,
      fetchImpl: async (url) => (String(url).includes('coinbase')
        ? new Response('blocked', { status: 451 })
        : Response.json({ 'hedera-hashgraph': { usd: 0.0451 } })),
    });
    assert.equal(out.priceUsd, 0.0451);
    assert.ok(out.source.startsWith('coingecko-reference'));
  });
});
