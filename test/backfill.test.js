import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { readMarketBackfill } from '../src/market/backfill.js';
import { createBackfillCheckpoints } from '../src/market/backfill-checkpoints.js';
import { extendMarketBackfill } from '../src/market/backfill-extension.js';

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

test('retries the same Mirror Node cursor after a connection or response body reset', async () => {
  const fixture = marketFixture({
    tokenB: whbar,
    events: [swap(START + 1, 0, 4000000, -100000000), swap(START + 2, 1, 6000000, -100000000)],
    closes: [],
  });
  const cursors = [];
  const signals = new Set();
  const reset = () => new TypeError('fetch failed', {
    cause: Object.assign(new Error('connection reset'), { code: 'ECONNRESET' }),
  });
  const result = await readMarketBackfill({
    tokenIds: [usdc.id],
    endUnixSeconds: END,
    async fetchImpl(url, options) {
      if (url.pathname === contractPath && url.searchParams.get('page') === '2') {
        cursors.push(url.href);
        signals.add(options.signal);
        if (cursors.length === 1) throw reset();
        if (cursors.length === 2) {
          return new Response(new ReadableStream({
            start(controller) { controller.error(reset()); },
          }));
        }
      }
      return fixture.fetchImpl(url, options);
    },
  });
  assert.equal(cursors.length, 3);
  assert.equal(new Set(cursors).size, 1);
  assert.equal(signals.size, 3);
  assert.equal(result.pools[0].events.length, 2);
  assert.equal(result.pools[0].eventPages, 10);
});

test('v2 extension retains the original data and appends the current epoch and exact requested pools', async () => {
  const originalPool = { contractId: '0.0.1461945', version: 'v1', original: 'retained' };
  const baselineReport = { contractId: originalPool.contractId, swaps: 3, volumeUsd: 10 };
  const baseline = {
    network: 'mainnet',
    priceMethod: 'historical_hourly_close_anchor_tiers',
    tokens: [{ id: '0.0.731861' }],
    pools: [originalPool],
    reports: {
      last60Days: { fromUnixSeconds: START, toUnixSecondsExclusive: END, pools: [baselineReport] },
      last30Days: { fromUnixSeconds: END - 30 * DAY, toUnixSecondsExclusive: END, pools: [baselineReport] },
    },
  };
  const sao = { id: '0.0.731861', symbol: 'SAUCE', decimals: 6, priceUsd: 0.02 };
  const withHbar = (id, contractId, tokenA, amountB) => ({
    id, contractId, tokenA, tokenB: whbar, amountA: '1000000', amountB, fee: 3000,
  });
  let selected;
  const result = await extendMarketBackfill(baseline, {
    now: END,
    onPools: (pools) => { selected = pools; },
    async fetchImpl(url) {
      if (url.pathname === '/v2/pools') return Response.json([
        withHbar(1, '0.0.4000000', sao, '100000000'),
        withHbar(2, '0.0.3951117', sao, '900000000'),
        withHbar(9, '0.0.3964804', usdc, '100000000'),
      ]);
      assert.deepEqual(selected, { hbarUsdc: '0.0.3964804', hbarSauce: '0.0.3951117' });
      if (url.pathname === '/v2/rewards') return Response.json([{
        epochNumber: 80,
        startTimestamp: END - 4 * DAY,
        endTimestamp: END + 10 * DAY,
        isActiveEpoch: false,
        inputsJson: {
          rewards: { SAUCE: 100, HBAR: 40 },
          pools: [
            { contractId: '0.0.3964804', currency: 'SAUCE', weight: 23.42 },
            { contractId: '0.0.3951117', currency: 'HBAR', weight: 50 },
          ],
        },
      }]);
      if (url.pathname.startsWith('/tokens/prices/')) return Response.json([]);
      assert.match(url.pathname, /0\.0\.(3951117|3964804)\/results\/logs$/);
      return Response.json({ logs: [], links: { next: null } });
    },
  });
  assert.equal(result.pools[0], originalPool);
  assert.equal(result.tokens, baseline.tokens);
  assert.deepEqual(result.pools.map(({ contractId }) => contractId), ['0.0.1461945', '0.0.3964804', '0.0.3951117']);
  assert.equal(result.reports.last60Days.pools[0], baselineReport);
  assert.equal(result.reports.last30Days.pools[0], baselineReport);
  assert.equal(result.reports.last60Days.fromUnixSeconds, START);
  assert.equal(result.reports.last60Days.toUnixSecondsExclusive, END);
  assert.equal(result.rewards.epochNumber, 80);
  assert.deepEqual(result.rewards.pools, {
    '0.0.1461945': { SAUCE: null, HBAR: null },
    '0.0.3964804': { SAUCE: 23.42, HBAR: 0 },
    '0.0.3951117': { SAUCE: 0, HBAR: 20 },
  });
});

test('pool-day checkpoint reuses saved history after a restart and keeps windows distinct', async (t) => {
  const directory = await mkdtemp(join(tmpdir(), 'hubx-backfill-checkpoint-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const options = {
    network: 'mainnet',
    pool: { contractId, version: 'v2', tokenA: usdc, tokenB: whbar },
    from: START,
    to: START + DAY,
  };
  const history = { eventPages: 4, events: [{ type: 'mint', timestamp: `${START}.000000001` }] };
  assert.deepEqual(await createBackfillCheckpoints(directory)(options, async () => history), {
    ...history, cached: false,
  });
  const resumed = createBackfillCheckpoints(directory);
  assert.deepEqual(await resumed(options, async () => assert.fail('The saved day should skip the network')), {
    ...history, cached: true,
  });
  assert.deepEqual(await resumed({ ...options, from: START + DAY, to: START + 2 * DAY }, async () => ({
    events: [], eventPages: 1,
  })), { events: [], eventPages: 1, cached: false });
});
