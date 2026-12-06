import assert from 'node:assert/strict';
import { once } from 'node:events';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { decodePaymentRequiredHeader, decodePaymentSignatureHeader, encodePaymentRequiredHeader, encodePaymentResponseHeader } from '@x402/core/http';
import { x402ResourceServer } from '@x402/core/server';
import { ExactHederaScheme } from '@x402/hedera/exact/server';
import { makePaymentAudit, readMarketBrief } from '../src/desk/brief.js';
import { buyMarketBrief, buyVerdict } from '../src/desk/buy.js';
import { buyX402Resource } from '../src/desk/generic-buy.js';
import { createLedgerLogger } from '../src/desk/ledger.js';
import { BRIEF_PRICE_ATOMIC, PAYMENT_NETWORK, TESTNET_USDC } from '../src/desk/offer.js';
import { createDeskApp } from '../src/desk/server.js';

test('market brief preserves incomplete event coverage and counts swaps separately', async () => {
  const tokenId = '0.0.731861';
  const contractId = '0.0.3951117';
  const brief = await readMarketBrief(tokenId, {
    readSnapshot: async (options) => {
      assert.deepEqual(options, { network: 'mainnet', tokenIds: [tokenId] });
      return {
        network: 'mainnet',
        asOf: '2026-12-04T16:00:00.000Z',
        eventWindow: { fromUnixSeconds: 1796313600, toUnixSecondsExclusive: 1796400000 },
        tokens: [{ id: tokenId, symbol: 'SAUCE', priceUsd: 0.007, poolContractId: contractId }],
        pools: [{
          contractId,
          version: 'v2',
          liquidityUsd: null,
          eventWindowComplete: false,
          events: [{ type: 'swap' }, { type: 'mint' }, { type: 'burn' }],
        }],
      };
    },
  });
  assert.equal(brief.activity.observedSwaps, 1);
  assert.equal(brief.activity.eventWindowComplete, false);
  assert.equal(brief.pool.liquidityUsd, null);
  assert.equal(brief.token.id, tokenId);
});

test('HCS receipt ties market evidence to a confirmed payment in atomic units', () => {
  const brief = { token: { id: '0.0.731861' }, marketNetwork: 'mainnet', asOf: '2026-12-04T16:00:00.000Z' };
  const requirements = { network: 'hedera:testnet', asset: '0.0.429274', amount: '10000' };
  const result = { success: true, transaction: '0.0.123@1796400000.000000001' };
  const audit = makePaymentAudit({ result, requirements }, brief);
  assert.equal(audit.amountAtomic, '10000');
  assert.equal(audit.paymentNetwork, 'hedera:testnet');
  assert.equal(audit.marketNetwork, 'mainnet');
  assert.equal(audit.tokenId, brief.token.id);
  assert.equal(audit.paymentTransaction, result.transaction);
  assert.throws(() => makePaymentAudit({ result: { success: false }, requirements }, brief), /settled transaction/);
});

const tokenId = '0.0.731861';
const requestUrl = `http://127.0.0.1:3000/v1/market?tokenId=${tokenId}`;
const recipientId = '0.0.501';
const offer = {
  scheme: 'exact',
  network: PAYMENT_NETWORK,
  asset: TESTNET_USDC,
  amount: BRIEF_PRICE_ATOMIC,
  payTo: recipientId,
  maxTimeoutSeconds: 60,
  extra: { feePayer: '0.0.502' },
};

function paymentChallenge(overrides = {}) {
  return new Response(null, {
    status: 402,
    headers: {
      'PAYMENT-REQUIRED': encodePaymentRequiredHeader({
        x402Version: 2,
        resource: { url: requestUrl },
        accepts: [{ ...offer, ...overrides }],
      }),
    },
  });
}

test('buyer handles the SDK payment challenge and verifies the receipt for one request', async () => {
  let requests = 0;
  const transaction = '0.0.502@1796400000.000000001';
  const result = await buyMarketBrief(tokenId, {
    signer: {
      accountId: '0.0.500',
      async createPartiallySignedTransferTransaction(accepted) {
        assert.equal(accepted.amount, BRIEF_PRICE_ATOMIC);
        assert.equal(accepted.payTo, recipientId);
        return 'fixture-signed-transfer';
      },
    },
    recipientId,
    async fetchImpl(url, options) {
      assert.equal(url.href, requestUrl);
      assert.equal(options.redirect, 'error');
      const signature = new Headers(options.headers).get('payment-signature');
      if (++requests === 1) {
        assert.equal(signature, null);
        return paymentChallenge();
      }
      assert.equal(decodePaymentSignatureHeader(signature).payload.transaction, 'fixture-signed-transfer');
      return Response.json({ type: 'market_brief', token: { id: tokenId } }, {
        headers: {
          'PAYMENT-RESPONSE': encodePaymentResponseHeader({ success: true, network: PAYMENT_NETWORK, transaction }),
        },
      });
    },
  });
  assert.equal(requests, 2);
  assert.equal(result.settlement.transaction, transaction);
  assert.equal(result.brief.token.id, tokenId);
});

test('buyer rejects changed payment terms before it asks the signer to authorize', async () => {
  for (const override of [
    { payTo: '0.0.999' },
    { amount: '10001' },
    { network: 'hedera:mainnet' },
    { extra: { ...offer.extra, assetTransferMethod: 'transferExecutor' } },
    { extra: { ...offer.extra, splits: [{ payTo: '0.0.999', amount: BRIEF_PRICE_ATOMIC }] } },
  ]) {
    await assert.rejects(buyMarketBrief(tokenId, {
      signer: {
        accountId: '0.0.500',
        async createPartiallySignedTransferTransaction() {
          assert.fail('The buyer should reject the offer before signing');
        },
      },
      recipientId,
      async fetchImpl() {
        return paymentChallenge(override);
      },
    }), /did not offer the expected/);
  }
});

test('buyer sends no second paid request if settlement is unconfirmed', async () => {
  let requests = 0;
  await assert.rejects(buyMarketBrief(tokenId, {
    signer: {
      accountId: '0.0.500',
      async createPartiallySignedTransferTransaction() {
        return 'fixture-signed-transfer';
      },
    },
    recipientId,
    async fetchImpl() {
      return ++requests === 1 ? paymentChallenge() : new Response(null, { status: 502 });
    },
  }), /no settlement receipt/);
  assert.equal(requests, 2);
});

test('paid verdict returns the scored pool and logs its settlement, while missing pools bypass payment', async (t) => {
  const poolId = '0.0.3951117';
  const route = {
    id: `lp-${poolId}`, lane: 'route', asset: 'SAUCE/HBAR', chain: 'hedera',
    label: 'TOP_PICK', reason: 'Steady fees', readings: { poolId }, ts: '2026-12-05T04:00:00Z',
  };
  const directory = await mkdtemp(join(tmpdir(), 'hubx-verdict-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const verdictPath = join(directory, 'routes.json');
  await writeFile(verdictPath, JSON.stringify([route]));
  const tx = '0.0.502@1796400000.000000001';
  const messageTransaction = 'https://hashscan.io/testnet/transaction/0.0.501-1796400000-000000002';
  const message = 'https://testnet.mirrornode.hedera.com/api/v1/topics/0.0.601/messages/1';
  const publicOrigin = 'https://hubx.example';
  const ledgerEvents = [];
  let settled = 0;
  const paymentServer = new x402ResourceServer({
    async getSupported() {
      return { kinds: [{ x402Version: 2, scheme: 'exact', network: PAYMENT_NETWORK, extra: offer.extra }], extensions: [], signers: {} };
    },
    async verify() { return { isValid: true, payer: '0.0.500' }; },
    async settle() {
      settled++;
      return { success: true, network: PAYMENT_NETWORK, transaction: tx, amount: BRIEF_PRICE_ATOMIC, payer: '0.0.500' };
    },
  });
  paymentServer.register(PAYMENT_NETWORK, new ExactHederaScheme({
    defaultAssets: { [PAYMENT_NETWORK]: { asset: TESTNET_USDC, decimals: 6 } },
  }));
  const app = createDeskApp({
    paymentServer, payTo: recipientId, topicId: '0.0.601', verdictPath, publicOrigin,
    async logLedger(event) {
      ledgerEvents.push(event);
      return { hashScanMessageTransaction: messageTransaction, hashScanTopic: 'https://hashscan.io/testnet/topic/0.0.601', sequence: '1', message };
    },
  });
  const server = app.listen(0, '127.0.0.1');
  t.after(() => new Promise(resolve => server.close(resolve)));
  await once(server, 'listening');
  const { port } = server.address();
  const dashboard = await fetch(`http://127.0.0.1:${port}/`);
  assert.equal(dashboard.status, 200);
  assert.match(await dashboard.text(), /Pool verdicts/);
  const snapshot = await fetch(`http://127.0.0.1:${port}/v1/pools`);
  assert.equal(snapshot.status, 200);
  assert.equal(snapshot.headers.has('payment-required'), false);
  assert.deepEqual(await snapshot.json(), {
    pools: [{
      poolId, pair: route.asset, verdict: route.label, reason: route.reason,
      scoredAt: route.ts, windowEnd: null, apr30: null, apr60: null, liquidityUsd: null,
    }],
    profile: 'balanced',
    sizeScale: 1,
    offer: { path: '/verdict', amountAtomic: BRIEF_PRICE_ATOMIC, network: PAYMENT_NETWORK },
    ledger: { topicId: '0.0.601', asset: '0.0.429274', network: PAYMENT_NETWORK },
  });
  const risk = await fetch(`http://127.0.0.1:${port}/v1/hbar-risk`);
  assert.equal(risk.status, 200);
  assert.equal(risk.headers.has('payment-required'), false);
  assert.equal(risk.headers.get('cache-control'), 'no-store');
  const comparison = await risk.json();
  assert.ok(['OK', 'WARN', 'BLOCK', 'UNRESOLVED'].includes(comparison.status));
  assert.ok(Number.isFinite(Date.parse(comparison.checkedAt)));
  assert.equal(ledgerEvents.length, 0);

  const unknown = await fetch(`http://127.0.0.1:${port}/verdict?asset=0.0.42`);
  assert.equal(unknown.status, 404);
  assert.equal(unknown.headers.has('payment-required'), false);
  await unknown.body.cancel();

  const result = await buyVerdict(poolId, {
    origin: publicOrigin,
    recipientId,
    fetchImpl(url, options) {
      assert.equal(url.origin, publicOrigin);
      const local = new URL(url.pathname + url.search, `http://127.0.0.1:${port}`);
      return fetch(local, {
        ...options,
        headers: { ...options.headers, 'X-Forwarded-Proto': 'http', 'X-Forwarded-Host': 'fixture.invalid' },
      });
    },
    signer: {
      accountId: '0.0.500',
      async createPartiallySignedTransferTransaction() { return 'fixture-signed-transfer'; },
    },
  });
  assert.equal(result.verdict.verdict, 'TOP_PICK');
  assert.deepEqual(result.verdict.route, route);
  assert.equal(settled, 1);
  assert.equal(ledgerEvents.length, 2);
  assert.equal(ledgerEvents[0].details.verdictId, route.id);
  assert.equal(ledgerEvents[0].details.paymentTransaction, tx);
  assert.equal(ledgerEvents[1].type, 'fee_in');
  assert.equal(ledgerEvents[1].details.kind, 'verdict_sale');
  assert.equal(ledgerEvents[1].details.amountAtomic, BRIEF_PRICE_ATOMIC);
  assert.equal(ledgerEvents[1].details.paymentTransaction, tx);
  assert.equal(result.hashScanPayment, 'https://hashscan.io/testnet/transaction/0.0.502-1796400000-000000001');
  assert.equal(result.ledger.hashScanMessageTransaction, messageTransaction);
  assert.equal(result.ledger.message, message);
});

test('settled verdict replays per Idempotency-Key without a second charge', async (t) => {
  const poolId = '0.0.3951117';
  const route = {
    id: `lp-${poolId}`, lane: 'route', asset: 'SAUCE/HBAR', chain: 'hedera',
    label: 'TOP_PICK', reason: 'Steady fees', readings: { poolId }, ts: '2026-12-05T04:00:00Z',
  };
  const directory = await mkdtemp(join(tmpdir(), 'hubx-verdict-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const verdictPath = join(directory, 'routes.json');
  await writeFile(verdictPath, JSON.stringify([route]));
  const publicOrigin = 'https://hubx.example';
  let settled = 0;
  const paymentServer = new x402ResourceServer({
    async getSupported() {
      return { kinds: [{ x402Version: 2, scheme: 'exact', network: PAYMENT_NETWORK, extra: offer.extra }], extensions: [], signers: {} };
    },
    async verify() { return { isValid: true, payer: '0.0.500' }; },
    async settle() {
      settled++;
      return { success: true, network: PAYMENT_NETWORK, transaction: '0.0.502@1796400000.000000001', amount: BRIEF_PRICE_ATOMIC, payer: '0.0.500' };
    },
  });
  paymentServer.register(PAYMENT_NETWORK, new ExactHederaScheme({
    defaultAssets: { [PAYMENT_NETWORK]: { asset: TESTNET_USDC, decimals: 6 } },
  }));
  const app = createDeskApp({
    paymentServer, payTo: recipientId, topicId: '0.0.601', verdictPath, publicOrigin,
    async logLedger() {
      return { hashScanMessageTransaction: 'x', hashScanTopic: 'y', sequence: '1', message: 'z' };
    },
  });
  const server = app.listen(0, '127.0.0.1');
  t.after(() => new Promise(resolve => server.close(resolve)));
  await once(server, 'listening');
  const { port } = server.address();

  // The 402 challenge itself advertises idempotency support so buyers can
  // tell a retry is safe before trying it (Shopper feedback, entry #40).
  const challenge = await fetch(`http://127.0.0.1:${port}/verdict?asset=${poolId}`);
  assert.equal(challenge.status, 402);
  const required = decodePaymentRequiredHeader(challenge.headers.get('payment-required'));
  assert.equal(required.extensions['payment-identifier'].info.required, false);
  await challenge.body.cancel();

  process.env.HUBX_IDEMPOTENCY_KEY = 'shopper-retry-key-1';
  t.after(() => { delete process.env.HUBX_IDEMPOTENCY_KEY; });
  const bought = await buyVerdict(poolId, {
    origin: publicOrigin,
    recipientId,
    fetchImpl(url, options) {
      const local = new URL(url.pathname + url.search, `http://127.0.0.1:${port}`);
      return fetch(local, {
        ...options,
        headers: { ...options.headers, 'X-Forwarded-Proto': 'http', 'X-Forwarded-Host': 'fixture.invalid' },
      });
    },
    signer: {
      accountId: '0.0.500',
      async createPartiallySignedTransferTransaction() { return 'fixture-signed-transfer'; },
    },
  });
  assert.equal(bought.idempotencyKey, 'shopper-retry-key-1');
  assert.equal(settled, 1);

  // Retry with the same key and no payment: replayed, not re-charged.
  const replay = await fetch(`http://127.0.0.1:${port}/verdict?asset=${poolId}`, {
    headers: { 'Idempotency-Key': 'shopper-retry-key-1' },
  });
  assert.equal(replay.status, 200);
  assert.equal(replay.headers.get('hubx-idempotent-replay'), 'true');
  assert.equal((await replay.json()).verdict, 'TOP_PICK');
  assert.equal(settled, 1);
});

test('paid /ask cites only existing verdict ids, books inference cost, and replays free', async (t) => {
  const poolId = '0.0.3951117';
  const route = {
    id: `lp-${poolId}`, lane: 'route', asset: 'SAUCE/HBAR', chain: 'hedera',
    label: 'TOP_PICK', reason: 'Steady fees', readings: { poolId }, ts: '2026-12-05T04:00:00Z',
  };
  const directory = await mkdtemp(join(tmpdir(), 'hubx-ask-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const verdictPath = join(directory, 'routes.json');
  await writeFile(verdictPath, JSON.stringify([route]));
  let settled = 0;
  const ledgerEvents = [];
  const paymentServer = new x402ResourceServer({
    async getSupported() {
      return { kinds: [{ x402Version: 2, scheme: 'exact', network: PAYMENT_NETWORK, extra: offer.extra }], extensions: [], signers: {} };
    },
    async verify() { return { isValid: true, payer: '0.0.500' }; },
    async settle() {
      settled++;
      return { success: true, network: PAYMENT_NETWORK, transaction: '0.0.502@1796400000.000000001', amount: '50000', payer: '0.0.500' };
    },
  });
  paymentServer.register(PAYMENT_NETWORK, new ExactHederaScheme({
    defaultAssets: { [PAYMENT_NETWORK]: { asset: TESTNET_USDC, decimals: 6 } },
  }));
  const app = createDeskApp({
    paymentServer, payTo: recipientId, topicId: '0.0.601', verdictPath,
    askInferenceFn: async () => ({
      text: 'Supply [lp-0.0.3951117] now. [lp-0.0.9999999] would be invented.',
      amountAtomic: '3000',
      asset: TESTNET_USDC,
      settlement: { transaction: '0.0.7162784@1796400000.000000001', amount: '3000' },
    }),
    async logLedger(event) {
      ledgerEvents.push(event);
      return { hashScanMessageTransaction: 'x', hashScanTopic: 'y', sequence: '1', message: 'z' };
    },
  });
  const server = app.listen(0, '127.0.0.1');
  t.after(() => new Promise(resolve => server.close(resolve)));
  await once(server, 'listening');
  const { port } = server.address();

  const bought = await buyX402Resource({
    signer: {
      accountId: '0.0.500',
      async createPartiallySignedTransferTransaction() { return 'fixture-signed-transfer'; },
    },
    url: `http://127.0.0.1:${port}/ask`,
    method: 'POST',
    body: { question: 'where should I put 1 HBAR conservatively?' },
    maxAmountAtomic: '100000',
  });
  assert.equal(bought.charged, true);
  assert.equal(bought.amountAtomic, '50000');
  assert.equal(bought.resource.modelUsed, true);
  assert.deepEqual(bought.resource.citations, ['lp-0.0.3951117']);
  assert.equal(settled, 1);
  assert.ok(ledgerEvents.some((e) => e.type === 'fee_in' && e.details.kind === 'ask_sale'));
  assert.ok(ledgerEvents.some((e) => e.type === 'cost_out' && e.details.kind === 'inference_purchase'));

  const replay = await fetch(`http://127.0.0.1:${port}/ask`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', 'Idempotency-Key': bought.idempotencyKey },
    body: JSON.stringify({ question: 'where should I put 1 HBAR conservatively?' }),
  });
  assert.equal(replay.status, 200);
  assert.equal(replay.headers.get('hubx-idempotent-replay'), 'true');
  assert.equal(settled, 1);
});

test('live demo endpoint refuses cleanly when no demo buyer is configured, and /docs serves the README', async (t) => {
  const directory = await mkdtemp(join(tmpdir(), 'hubx-demoep-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const verdictPath = join(directory, 'routes.json');
  await writeFile(verdictPath, JSON.stringify([]));
  const paymentServer = new x402ResourceServer({
    async getSupported() {
      return { kinds: [{ x402Version: 2, scheme: 'exact', network: PAYMENT_NETWORK, extra: offer.extra }], extensions: [], signers: {} };
    },
    async verify() { return { isValid: true, payer: '0.0.500' }; },
    async settle() { return { success: true, network: PAYMENT_NETWORK, transaction: '0.0.502@1796400000.000000001', amount: '10000', payer: '0.0.500' }; },
  });
  paymentServer.register(PAYMENT_NETWORK, new ExactHederaScheme({
    defaultAssets: { [PAYMENT_NETWORK]: { asset: TESTNET_USDC, decimals: 6 } },
  }));
  const app = createDeskApp({ paymentServer, payTo: recipientId, topicId: '0.0.601', verdictPath });
  const server = app.listen(0, '127.0.0.1');
  t.after(() => new Promise(resolve => server.close(resolve)));
  await once(server, 'listening');
  const { port } = server.address();

  const demo = await fetch(`http://127.0.0.1:${port}/demo/run`, { method: 'POST' });
  assert.equal(demo.status, 503);
  assert.match((await demo.json()).error, /not configured/);

  const docs = await fetch(`http://127.0.0.1:${port}/docs`);
  assert.equal(docs.status, 200);
  assert.match(docs.headers.get('content-type') ?? '', /markdown/);
  assert.match(await docs.text(), /HubX/);
});

test('ledger rejects invalid envelopes before any network request', async () => {
  const logLedger = createLedgerLogger(null, '0.0.601');
  await assert.rejects(logLedger({ type: 'other', details: {} }), /supported type/);
  await assert.rejects(logLedger({ type: 'trade', ts: 'yesterday', details: {} }), /valid timestamp/);
  await assert.rejects(logLedger({ type: 'cost_out', details: { note: 'a'.repeat(1024) } }), /exceeds 1024/);
});

test('live demo stops at the daily limit and returns the recorded run with links', async (t) => {
  const directory = await mkdtemp(join(tmpdir(), 'hubx-demolimit-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const verdictPath = join(directory, 'routes.json');
  await writeFile(verdictPath, JSON.stringify([]));
  const statePath = join(directory, 'demo-state.json');
  await writeFile(statePath, JSON.stringify({
    day: new Date().toISOString().slice(0, 10), runCount: 15, lastRunAt: 0,
    lastExecuted: { at: '2026-12-06T10:00:00.000Z', pair: 'SAUCE/HBAR', verdict: 'TOP_PICK', decision: 'verdict_supply', swapTransactionId: '0.0.11740066@1796553284.832609535', sequences: [190, 191] },
    lastRefusal: { at: '2026-12-06T10:00:01.000Z', pair: 'SAUCE/HBAR', verdict: 'AVOID', decision: 'verdict_avoid', sequences: [192] },
  }));
  const saved = { id: process.env.HEDERA_BUYER_ID, key: process.env.HEDERA_BUYER_KEY, path: process.env.HUBX_DEMO_STATE_PATH };
  process.env.HEDERA_BUYER_ID = '0.0.700';
  process.env.HEDERA_BUYER_KEY = 'unused-before-limit';
  process.env.HUBX_DEMO_STATE_PATH = statePath;
  t.after(() => {
    for (const [name, value] of [['HEDERA_BUYER_ID', saved.id], ['HEDERA_BUYER_KEY', saved.key], ['HUBX_DEMO_STATE_PATH', saved.path]]) {
      if (value === undefined) delete process.env[name]; else process.env[name] = value;
    }
  });
  const paymentServer = new x402ResourceServer({
    async getSupported() {
      return { kinds: [{ x402Version: 2, scheme: 'exact', network: PAYMENT_NETWORK, extra: offer.extra }], extensions: [], signers: {} };
    },
  });
  paymentServer.register(PAYMENT_NETWORK, new ExactHederaScheme({
    defaultAssets: { [PAYMENT_NETWORK]: { asset: TESTNET_USDC, decimals: 6 } },
  }));
  const app = createDeskApp({ paymentServer, payTo: recipientId, topicId: '0.0.601', verdictPath });
  const server = app.listen(0, '127.0.0.1');
  t.after(() => new Promise(resolve => server.close(resolve)));
  await once(server, 'listening');
  const { port } = server.address();

  const demo = await fetch(`http://127.0.0.1:${port}/demo/run`, { method: 'POST' });
  assert.equal(demo.status, 429);
  const body = await demo.json();
  assert.equal(body.limitReached, true);
  assert.match(body.error, /limit reached for today/);
  assert.match(body.resetsAt, /T00:00:00\.000Z$/);
  assert.equal(body.status.runsLimit, 15);
  assert.match(body.recordedRun.executed.swapLink, /hashscan\.io\/testnet\/transaction\/0\.0\.11740066-1796553284-832609535$/);
  assert.deepEqual(body.recordedRun.executed.hcsLinks.map((link) => link.split('/').at(-1)), ['190', '191']);
  assert.match(body.recordedRun.refusal.hcsLinks[0], /\/topics\/0\.0\.601\/messages\/192$/);
});
