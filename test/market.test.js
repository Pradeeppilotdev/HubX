import assert from 'node:assert/strict';
import { test } from 'node:test';
import { decodePoolLog } from '../src/market/events.js';
import { readMarketSnapshot, readTransactionPayer } from '../src/market/snapshot.js';

const sauce = { id: '0.0.731861', symbol: 'SAUCE', decimals: 6, priceUsd: 0.02 };
const hbar = { id: '0.0.1456986', symbol: 'HBAR', decimals: 8, priceUsd: 0.05 };
const contractId = '0.0.3951117';
const timestamp = '1796385000.000000013';
const v1Swap = '0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822';
const v2Swap = '0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67';
const v2Mint = '0x7a53080ba414158be7ec69b987b5fb7d07dee101fe85488f0853ae16239d0bde';
const v2Burn = '0x0c396cd989a39f4459b5fa1aed6a9a8dcdbc45908acfd67e028cd568da98982c';

function log(topic, amounts, index = 1) {
  return {
    index,
    timestamp,
    transaction_hash: '0x1234',
    topics: [topic],
    data: '0x' + amounts.map((amount) => BigInt.asUintN(256, BigInt(amount)).toString(16).padStart(64, '0')).join(''),
  };
}

test('decodes direction and decimal units for V1 and V2 swap logs', () => {
  const pool = { contractId, tokenA: sauce, tokenB: hbar };
  const v1 = decodePoolLog({ ...pool, version: 'v1' }, log(v1Swap, [0, 100_000_000, 2_500_000, 0]));
  const v2 = decodePoolLog({ ...pool, version: 'v2' }, log(v2Swap, [-2_500_000, 100_000_000, 1, 2, -3]));
  assert.deepEqual(v2, v1);
  assert.equal(v2.deltaA, '-2500000');
  assert.equal(v2.soldTokenId, hbar.id);
  assert.equal(v2.boughtTokenId, sauce.id);
  assert.equal(v2.notionalUsdAtSnapshotPrice, 0.05);
});

test('decodes liquidity flows without mistaking V2 liquidity units for reserves', () => {
  const pool = { contractId, tokenA: sauce, tokenB: hbar, version: 'v2' };
  const mint = decodePoolLog(pool, log(v2Mint, [0, 999, 100, 200]));
  const burn = decodePoolLog(pool, log(v2Burn, [999, 40, 50]));
  assert.deepEqual([mint.deltaA, mint.deltaB, burn.deltaA, burn.deltaB], ['100', '200', '-40', '-50']);
  assert.equal(decodePoolLog(pool, log('0x1234', [0])), null);
  assert.throws(() => decodePoolLog(pool, log(v2Burn, [1, 2])), /Invalid v2 burn log/);
});

function mockMarket() {
  const requests = [];
  const pool = { id: 2, contractId, tokenA: sauce, tokenB: hbar, amountA: '100000000', amountB: '10000000000', fee: 3000 };
  const event = log(v2Swap, [2_500_000, -100_000_000, 1, 2, 3], 4);
  const fetchImpl = async (url) => {
    requests.push(url);
    if (url.pathname === '/pools') return Response.json([]);
    if (url.pathname === '/v2/pools') {
      return Response.json([{ ...pool, id: 1, contractId: '0.0.1', amountA: '-12', amountB: '999999999999' }, pool]);
    }
    if (url.pathname.startsWith('/tokens/prices/')) {
      return Response.json([{ timestampSeconds: 1796385600, closeUsd: 0.02 }]);
    }
    if (url.pathname.startsWith('/api/v1/tokens/')) return Response.json({ total_supply: '100000000' });
    if (url.pathname === '/api/v1/transactions') {
      return Response.json({ transactions: [{ consensus_timestamp: timestamp, transaction_id: '0.0.123-1796385000-000000001' }] });
    }
    if (url.pathname === `/api/v1/contracts/${contractId}/results/logs`) {
      return url.searchParams.has('index')
        ? Response.json({ logs: [event, log(v2Burn, [1, 2, 3], 2)], links: { next: null } })
        : Response.json({ logs: [event], links: { next: url.pathname + '?index=lt:5' } });
    }
    throw new Error(`Unexpected request: ${url}`);
  };
  return { requests, fetchImpl };
}

test('chooses a valid shared pool, deduplicates pages, and returns payer and coverage', async () => {
  const { fetchImpl, requests } = mockMarket();
  const options = { tokenIds: [sauce.id, hbar.id], now: 1796386800_000, lookbackHours: 1, fetchImpl };
  const snapshot = await readMarketSnapshot(options);
  assert.equal(snapshot.tokens.length, 2);
  assert.equal(snapshot.tokens[0].candles[0].closeUsd, 0.02);
  assert.equal(snapshot.tokens[0].totalSupplyValueUsd, 2);
  assert.equal(snapshot.pools.length, 1);
  const [pool] = snapshot.pools;
  assert.equal(pool.contractId, contractId);
  assert.equal(pool.liquidityUsd, 7);
  assert.equal(pool.feeBps, 30);
  assert.equal(pool.eventWindowComplete, true);
  assert.deepEqual(pool.events.map((event) => event.type), ['burn', 'swap']);
  const logsRequest = requests.find((url) => url.pathname.endsWith('/results/logs'));
  assert.deepEqual(logsRequest.searchParams.getAll('timestamp'), ['gte:1796383200.000000000', 'lt:1796386800.000000000']);
  assert.equal(await readTransactionPayer(timestamp, { fetchImpl }), '0.0.123');

  const capped = await readMarketSnapshot({ ...options, maxPages: 1 });
  assert.equal(capped.pools[0].eventWindowComplete, false);
  assert.equal(capped.pools[0].events.length, 1);
});
