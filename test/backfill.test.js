import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readMarketBackfill } from '../src/market/backfill.js';

const DAY = 86400;
const HOUR = 3600;
const END = Date.UTC(2026, 11, 4) / 1000;
const START = END - 60 * DAY;
const LEGACY_DAY = Date.UTC(2026, 10, 20) / 1000;
const CURRENT_DAY = Date.UTC(2026, 10, 28) / 1000;
const contractId = '0.0.3951117';
const contractPath = `/api/v1/contracts/${contractId}/results/logs`;
const unanchored = { id: '0.0.98765', symbol: 'HBAR', decimals: 6, priceUsd: 1000000 };
const usdc = { id: '0.0.456858', symbol: 'USDC', decimals: 6, priceUsd: 999 };
const whbar = { id: '0.0.1456986', symbol: 'HBAR', decimals: 8, priceUsd: 999 };

function swap(time, index, deltaA, deltaB) {
  return {
    index,
    timestamp: `${time}.000000001`,
    transaction_hash: '0x1234',
    topics: ['0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67'],
    data: '0x' + [deltaA, deltaB, 0, 0, 0].map((n) => BigInt.asUintN(256, BigInt(n)).toString(16).padStart(64, '0')).join(''),
  };
}

function marketFixture({ tokenB, events, closes }) {
  const queries = [];
  const fetchImpl = async (url) => {
    queries.push(url);
    if (url.pathname === '/pools') return Response.json([]);
    if (url.pathname === '/v2/pools') {
      return Response.json([{
        id: 2, contractId, tokenA: usdc, tokenB, amountA: '9000000', amountB: '10000000', fee: 3000,
      }]);
    }
    if (url.pathname.startsWith('/tokens/prices/')) {
      const id = url.pathname.split('/').at(-1);
      const from = Number(url.searchParams.get('from'));
      const to = Number(url.searchParams.get('to'));
      assert.equal(url.searchParams.get('interval'), 'HOUR');
      return Response.json(closes.filter((candle) => (
        candle.tokenId === id && candle.timestampSeconds >= from && candle.timestampSeconds <= to
      )));
    }
    if (url.pathname === contractPath) {
      const [from, to] = url.searchParams.getAll('timestamp').map((part) => Number(part.slice(part.indexOf(':') + 1)));
      const logs = events.filter((event) => Number(event.timestamp) >= from && Number(event.timestamp) < to);
      const page = url.searchParams.get('page');
      if (logs.length >= 2 && page === null) {
        const next = new URL(url);
        next.searchParams.set('page', '2');
        return Response.json({ logs: [logs[0]], links: { next: next.pathname + next.search } });
      }
      return Response.json({ logs, links: { next: null } });
    }
    throw new Error(`Unexpected request: ${url}`);
  };
  return { queries, fetchImpl };
}

test('rebuilds volume on both sides of the change and derives 30 days from the same swaps', async () => {
  const { queries, fetchImpl } = marketFixture({
    tokenB: unanchored,
    events: [
      swap(START + 1, 0, 4000000, -10000000),
      swap(LEGACY_DAY + 1, 1, -6000000, 10000000),
      swap(CURRENT_DAY + 1, 2, 4000000, -10000000),
      swap(CURRENT_DAY + 2 * HOUR + 1, 3, 9000000, -10000000),
    ],
    closes: [
      { tokenId: usdc.id, timestampSeconds: START, closeUsd: 1, volumeUsd: 9000000 },
      { tokenId: usdc.id, timestampSeconds: LEGACY_DAY, closeUsd: 1, volumeUsd: 8800000 },
      { tokenId: usdc.id, timestampSeconds: CURRENT_DAY, closeUsd: 1, volumeUsd: 5 },
      { tokenId: usdc.id, timestampSeconds: CURRENT_DAY + 3 * HOUR, closeUsd: 1, volumeUsd: 9 },
    ],
  });
  const backfill = await readMarketBackfill({ tokenIds: [unanchored.id], endUnixSeconds: END, fetchImpl });
  const [pool] = backfill.pools;
  assert.equal(pool.daily.length, 60);
  assert.equal(pool.events.length, 4);
  assert.deepEqual(pool.events.map(({ volumeUsd }) => volumeUsd), [4, 6, 4, null]);
  assert.equal(pool.events[3].pricingStatus, 'missing_hourly_close');
  assert.equal(pool.events[0].priceBasis[0].tokenId, usdc.id);
  assert.equal(Object.hasOwn(pool.events[0], 'notionalUsdAtSnapshotPrice'), false);
  assert.equal(backfill.reports.last60Days.fromUnixSeconds, START);
  assert.equal(backfill.reports.last30Days.fromUnixSeconds, END - 30 * DAY);
  assert.deepEqual(backfill.reports.last60Days.pools[0], { contractId, swaps: 4, pricedSwaps: 3, unpricedSwaps: 1, volumeUsd: 14 });
  assert.deepEqual(backfill.reports.last30Days.pools[0], { contractId, swaps: 3, pricedSwaps: 2, unpricedSwaps: 1, volumeUsd: 10 });
  const logPages = queries.filter((url) => url.pathname === contractPath);
  assert.equal(logPages.filter((url) => !url.searchParams.has('page')).length, 9);
  assert.equal(logPages.filter((url) => url.searchParams.has('page')).length, 1);
  assert.equal(queries.some((url) => url.pathname.endsWith(unanchored.id)), false);
});

test('counts a two-anchor swap once and labels an unpriced day separately from a quiet day', async () => {
  const { fetchImpl } = marketFixture({
    tokenB: whbar,
    events: [
      swap(CURRENT_DAY + 2, 4, 10000000, -10000000000),
      swap(CURRENT_DAY + DAY + 2, 5, 10000000, -10000000000),
    ],
    closes: [
      { tokenId: usdc.id, timestampSeconds: CURRENT_DAY, closeUsd: 1 },
      { tokenId: whbar.id, timestampSeconds: CURRENT_DAY, closeUsd: 0.12 },
    ],
  });
  const backfill = await readMarketBackfill({ tokenIds: [usdc.id, whbar.id], endUnixSeconds: END, fetchImpl });
  const [pool] = backfill.pools;
  assert.equal(pool.events[0].volumeUsd, 11);
  assert.equal(pool.events[0].priceBasis.length, 2);
  assert.equal(pool.daily.find(({ fromUnixSeconds }) => fromUnixSeconds === CURRENT_DAY + DAY).volumeUsd, null);
  assert.equal(pool.daily[0].volumeUsd, 0);
});
