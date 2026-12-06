import { gzipSync } from 'node:zlib';
import { AsyncLocalStorage } from 'node:async_hooks';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { AccountInfoQuery, Client, PrivateKey } from '@hiero-ledger/sdk';
import { HTTPFacilitatorClient, x402HTTPResourceServer, x402ResourceServer } from '@x402/core/server';
import { paymentMiddlewareFromHTTPServer } from '@x402/express';
import { ExactHederaScheme } from '@x402/hedera/exact/server';
import express from 'express';
import { HEDERA_ENTITY_ID, makePaymentAudit, readMarketBrief } from './brief.js';
import { createLedgerLogger, hashScanTransaction } from './ledger.js';
import { declareDiscoveryExtension } from '@x402/extensions/bazaar';
import { readPoolSummaries, readPoolVerdict } from './verdict.js';
import { aggregateBooks, aggregateDaily } from './books.js';
import { buyX402Resource } from './generic-buy.js';
import { applyRisk, normalizeRisk, sizeScaleFor } from './risk-filter.js';
import { createClientHederaSigner } from '@x402/hedera';
import { handleMcp } from './mcp.js';
import { readHbarUsdComparison } from './oracle.js';
import { TESTNET_V2, buildInferencePrompt, executeTestnetSwap, parseLlmAction, runAgent } from './agent.js';
import { buyVerdict } from './buy.js';
import { loadDemoBudget, nextUtcMidnight, rollDemoDay, saveDemoBudget } from './demo-budget.js';
import { readFileSync } from 'node:fs';
import { readFile as readJsonFile } from 'node:fs/promises';
import { BRIEF_PRICE_ATOMIC, MARKET_PATH, PAYMENT_NETWORK, requireHttpsOrigin, PAYMENT_ASSET, VERDICT_PATH } from './offer.js';

const FACILITATOR_URL = process.env.HUBX_FACILITATOR_URL
  ?? (PAYMENT_NETWORK === 'hedera:mainnet' ? 'https://api.blocky402.com' : 'https://x402.org/facilitator');

// Advertised in every 402 challenge: buyers can retry safely with an
// Idempotency-Key and will be replayed, never double-charged.
const IDEMPOTENCY_EXTENSION = {
  'payment-identifier': {
    info: { required: false },
    schema: {
      $schema: 'https://json-schema.org/draft/2020-12/schema',
      type: 'object',
      properties: {
        required: { type: 'boolean' },
        id: { type: 'string', minLength: 16, maxLength: 128, pattern: '^[a-zA-Z0-9_-]+$' },
      },
      required: ['required'],
    },
  },
};
const publicDirectory = fileURLToPath(new URL('./public/', import.meta.url));

// Bazaar discovery metadata (h402 marketplace): safe example inputs buyers
// test-buy with, plus output examples matching the real response shapes.
const BAZAAR_VERDICT = declareDiscoveryExtension({
  method: 'GET',
  input: { asset: '0.0.3951117' },
  inputSchema: {
    properties: { asset: { type: 'string', pattern: '^0\\.0\\.\\d+$' } },
    required: ['asset'],
  },
  output: {
    example: {
      type: 'verdict',
      asset: '0.0.3951117',
      verdict: 'TOP_PICK',
      asOf: '2026-12-06T00:00:00.000Z',
      route: { id: 'lp-0.0.3951117', label: 'TOP_PICK' },
    },
  },
});
const BAZAAR_ASK = declareDiscoveryExtension({
  method: 'POST',
  bodyType: 'json',
  input: { question: 'Where should I put 1 HBAR conservatively?' },
  inputSchema: {
    properties: { question: { type: 'string' } },
    required: ['question'],
  },
  output: {
    example: {
      type: 'ask',
      answer: 'Supply SAUCE/HBAR (TOP_PICK) within your guardrails [lp-0.0.3951117].',
      citations: ['lp-0.0.3951117'],
      asOf: '2026-12-06T00:00:00.000Z',
    },
  },
});

function entityId(name, value) {
  if (!value || !HEDERA_ENTITY_ID.test(value)) throw new Error(`Set ${name} to a Hedera ID`);
  return value;
}

function readOperatorKey(value) {
  try {
    if (!value) throw new Error();
    return PrivateKey.fromString(value);
  } catch {
    throw new Error('Set HEDERA_OPERATOR_KEY to a valid testnet private key in DER format');
  }
}

function start() {
  const operatorId = entityId('HEDERA_OPERATOR_ID', process.env.HEDERA_OPERATOR_ID);
  const topicId = entityId('HEDERA_HCS_TOPIC_ID', process.env.HEDERA_HCS_TOPIC_ID);
  const payTo = entityId('HUBX_PAY_TO', process.env.HUBX_PAY_TO ?? operatorId);
  const port = Number(process.env.PORT ?? 3000);
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Set PORT to an available port number');

  const hederaClient = PAYMENT_NETWORK === 'hedera:mainnet' ? Client.forMainnet() : Client.forTestnet();
  const client = hederaClient.setOperator(operatorId, readOperatorKey(process.env.HEDERA_OPERATOR_KEY));
  const logLedger = createLedgerLogger(client, topicId);
  const paymentServer = new x402ResourceServer(new HTTPFacilitatorClient({ url: FACILITATOR_URL }));
  paymentServer.register(PAYMENT_NETWORK, new ExactHederaScheme({
    defaultAssets: { [PAYMENT_NETWORK]: { asset: PAYMENT_ASSET, decimals: 6 } },
  }));
  const app = createDeskApp({
    paymentServer, payTo, logLedger, topicId,
    verdictPath: process.env.HUBX_VERDICTS_PATH, publicOrigin: process.env.HUBX_PUBLIC_ORIGIN,
  });

  const server = app.listen(port, process.env.HUBX_HOST ?? '127.0.0.1', () => {
    console.log(`HubX desk listening on port ${port} (${PAYMENT_NETWORK})`);
  });
  server.on('error', (error) => {
    console.error(`HubX desk: ${error.message}`);
    client.close();
    process.exitCode = 1;
  });
  for (const signal of ['SIGINT', 'SIGTERM']) {
    process.once(signal, () => server.close(() => client.close()));
  }
}

export function createDeskApp({ paymentServer, payTo, logLedger, topicId, verdictPath, publicOrigin, askInferenceFn = null }) {
  const origin = publicOrigin === undefined ? undefined : requireHttpsOrigin(publicOrigin);
  const requests = new AsyncLocalStorage();
  paymentServer.onAfterSettle(async (context) => {
    const state = requests.getStore();
    const transaction = context.result.transaction;
    let details;
    try {
      if (!state?.result || !context.result.success || !transaction) throw new Error('Missing settled HubX request');
      details = state.path === MARKET_PATH ? makePaymentAudit(context, state.result)
        : state.path === VERDICT_PATH ? {
          asset: state.asset,
          verdict: state.result.verdict,
          verdictId: state.result.route.id,
          verdictAsOf: state.result.asOf,
          paymentNetwork: context.requirements.network,
          assetId: context.requirements.asset,
          amountAtomic: context.result.amount ?? context.requirements.amount,
          paymentTransaction: transaction,
        } : state.path === '/ask' ? {
          endpoint: 'ask',
          question: String(state.result.question ?? '').slice(0, 120),
          paymentNetwork: context.requirements.network,
          assetId: context.requirements.asset,
          amountAtomic: context.result.amount ?? context.requirements.amount,
          paymentTransaction: transaction,
        } : {
          lane: state.result.lane,
          paymentNetwork: context.requirements.network,
          assetId: context.requirements.asset,
          amountAtomic: context.result.amount ?? context.requirements.amount,
          paymentTransaction: transaction,
        };
      const record = await logLedger({ type: 'call', details });
      // Seller-side revenue booking: every settled call is fee_in income for
      // the desk account, whoever the buyer is (external agents included).
      // The buyer's own trader flow books the matching cost_out. A failed
      // fee_in write never fails the (already settled) customer response.
      try {
        await logLedger({
          type: 'fee_in',
          details: {
            actor: 'hubx-desk',
            kind: state.path === MARKET_PATH ? 'market_brief_sale' : state.path === VERDICT_PATH ? 'verdict_sale' : state.path === '/ask' ? 'ask_sale' : 'lane_sale',
            amountAtomic: context.result.amount ?? context.requirements.amount,
            asset: context.requirements.asset,
            paymentTransaction: transaction,
            ...(context.result.payer ? { payer: context.result.payer } : {}),
          },
        });
      } catch (feeError) {
        console.error(JSON.stringify({ feeInStatus: 'unconfirmed', paymentTransaction: transaction, error: feeError.message }));
      }
      state.response.set('HubX-Ledger-Transaction', record.hashScanMessageTransaction);
      state.response.set('HubX-Ledger-Topic', record.hashScanTopic);
      state.response.set('HubX-Ledger-Sequence', record.sequence);
      state.response.set('HubX-Ledger-Message', record.message);
      console.log(JSON.stringify({ ...record, paymentHashScan: hashScanTransaction(transaction) }));
    } catch (error) {
      console.error(JSON.stringify({
        ...(details ?? { paymentTransaction: transaction }),
        hcsTopicId: topicId,
        hcsStatus: 'submission_unconfirmed',
        error: error.message,
      }));
    }
  });

  const accepts = [{
    scheme: 'exact',
    network: PAYMENT_NETWORK,
    payTo,
    price: { asset: PAYMENT_ASSET, amount: BRIEF_PRICE_ATOMIC },
  }];
  const httpServer = new x402HTTPResourceServer(paymentServer, {
    [`GET ${MARKET_PATH}`]: {
      accepts,
      description: 'A SaucerSwap market brief for one Hedera token',
      mimeType: 'application/json',
      extensions: IDEMPOTENCY_EXTENSION,
    },
    [`GET ${VERDICT_PATH}`]: {
      accepts,
      description: 'A HubX verdict for one Hedera liquidity pool',
      mimeType: 'application/json',
      extensions: { ...IDEMPOTENCY_EXTENSION, ...BAZAAR_VERDICT },
    },
    'GET /v1/meme/full': {
      accepts,
      description: 'Full Hedera meme-lane verdicts (HubX)',
      mimeType: 'application/json',
      extensions: IDEMPOTENCY_EXTENSION,
    },
    'GET /v1/price/full': {
      accepts,
      description: 'Full Hyperliquid price-lane verdicts (HubX)',
      mimeType: 'application/json',
      extensions: IDEMPOTENCY_EXTENSION,
    },
    'POST /ask': {
      accepts: [{
        scheme: 'exact',
        network: PAYMENT_NETWORK,
        payTo,
        price: { asset: PAYMENT_ASSET, amount: '50000' },
      }],
      description: 'Ask HubX a natural-language question; the LLM answers only from existing lane verdicts and cites their ids',
      mimeType: 'application/json',
      extensions: { ...IDEMPOTENCY_EXTENSION, ...BAZAAR_ASK },
    },
  });
  if (origin !== undefined) {
    httpServer.onProtectedRequest(({ adapter }) => {
      const requestTarget = requests.getStore().requestTarget;
      adapter.getUrl = () => origin + requestTarget;
    });
  }
  const paywall = paymentMiddlewareFromHTTPServer(httpServer);
  const app = express();
  app.disable('x-powered-by');
  app.enable('case sensitive routing');
  app.enable('strict routing');
  app.get('/health', (_request, response) => response.json({ service: 'hubx', paymentNetwork: PAYMENT_NETWORK }));
  app.get('/v1/hbar-risk', async (_request, response) => {
    response.set('Cache-Control', 'no-store');
    const check = await readHbarUsdComparison();
    response.json({ ...check, checkedAt: new Date().toISOString() });
  });
  app.get('/', (_request, response) => response.sendFile('index.html', { root: publicDirectory }));
  app.use('/desk-assets', express.static(publicDirectory, { index: false }));
  app.get('/v1/pools', async (request, response) => {
    response.set('Cache-Control', 'no-store');
    try {
      const risk = normalizeRisk(request.query.risk);
      const filtered = applyRisk('pools', await readPoolSummaries({ path: verdictPath }), risk);
      response.json({
        pools: filtered.rows,
        profile: filtered.profile,
        sizeScale: filtered.sizeScale,
        offer: { path: VERDICT_PATH, amountAtomic: BRIEF_PRICE_ATOMIC, network: PAYMENT_NETWORK },
        ledger: { topicId, asset: PAYMENT_ASSET, network: PAYMENT_NETWORK },
      });
    } catch (error) {
      console.error(`HubX pools: ${error.message}`);
      response.status(503).json({ error: 'Pool verdicts unavailable' });
    }
  });
  // ETH lane (additive; files generated by eth-trading collector when run)
  const ethVerdictsPath = process.env.ETH_VERDICTS_PATH
    ?? fileURLToPath(new URL('../../eth-trading/out/verdicts.json', import.meta.url));
  const ethLeaderboardsPath = process.env.ETH_LEADERBOARDS_PATH
    ?? fileURLToPath(new URL('../../eth-trading/out/leaderboards.json', import.meta.url));
  async function readEthFile(path) {
    try {
      return JSON.parse(await readJsonFile(path, 'utf8'));
    } catch {
      return null;
    }
  }
  function riskyLane(lane, data, risk) {
    if (lane === 'oracle') {
      const filtered = applyRisk('oracle', Array.isArray(data.pools) ? data.pools : [], risk);
      return { ...data, pools: filtered.rows, profile: filtered.profile, sizeScale: filtered.sizeScale };
    }
    const items = applyRisk(lane, Array.isArray(data) ? data : (data.verdicts ?? []), risk).rows;
    const filtered = applyRisk(lane, items, risk);
    if (Array.isArray(data)) return { count: filtered.rows.length, verdicts: filtered.rows.slice(0, 50), profile: filtered.profile, sizeScale: filtered.sizeScale };
    return { ...data, verdicts: filtered.rows, profile: filtered.profile, sizeScale: filtered.sizeScale };
  }
  // ?view=summary: the website's slim copy (only the fields the page shows). Default response is unchanged.
  const SUMMARY_READING_KEYS = ['symbol', 'price_usd', 'priceUsd', 'marketCapUsd', 'mcapUsd', 'liquidityUsd', 'pool_id'];
  function summaryView(payload, request) {
    if (request.query.view !== 'summary' || !Array.isArray(payload?.verdicts)) return payload;
    const verdicts = payload.verdicts.map((verdict) => {
      const readings = verdict.readings ?? {};
      const slim = {};
      for (const key of SUMMARY_READING_KEYS) if (readings[key] != null) slim[key] = readings[key];
      if (readings.pool && typeof readings.pool === 'object') {
        slim.pool = { venue: readings.pool.venue, quote: readings.pool.quote, pool: readings.pool.pool };
      }
      if (readings.trust && typeof readings.trust === 'object') {
        slim.trust = { verdict: readings.trust.verdict, status: readings.trust.status };
      }
      return { id: verdict.id, lane: verdict.lane, asset: verdict.asset, chain: verdict.chain, label: verdict.label, reason: verdict.reason, action: verdict.action, ts: verdict.ts, readings: slim };
    });
    const { board, ...rest } = payload;
    return { ...rest, verdicts };
  }
  // Summary responses are gzipped when the browser accepts it (the public tunnel is slow on big JSON).
  function sendLane(request, response, payload) {
    if (request.query.view !== 'summary' || !/\bgzip\b/.test(request.get('accept-encoding') || '')) return response.json(payload);
    response.set('Content-Type', 'application/json; charset=utf-8');
    response.set('Content-Encoding', 'gzip');
    response.set('Vary', 'Accept-Encoding');
    return response.send(gzipSync(Buffer.from(JSON.stringify(payload))));
  }
  app.get('/v1/eth/verdicts', async (request, response) => {
    response.set('Cache-Control', 'no-store');
    const data = await readEthFile(ethVerdictsPath);
    if (!data) return response.status(503).json({ error: 'ETH lane verdicts unavailable' });
    return sendLane(request, response, summaryView(riskyLane('eth', data, normalizeRisk(request.query.risk)), request));
  });
  app.get('/v1/eth/leaderboards', async (_request, response) => {
    response.set('Cache-Control', 'no-store');
    const data = await readEthFile(ethLeaderboardsPath);
    if (!data) return response.status(503).json({ error: 'ETH lane leaderboards unavailable' });
    return response.json(Array.isArray(data) ? { leaderboards: data } : data);
  });
  const memeVerdictsPath = process.env.MEME_VERDICTS_PATH
    ?? fileURLToPath(new URL('../../meme-hedera/out/verdicts.json', import.meta.url));
  app.get('/v1/meme/verdicts', async (request, response) => {
    response.set('Cache-Control', 'no-store');
    const data = await readEthFile(memeVerdictsPath);
    if (!data) return response.status(503).json({ error: 'Meme lane verdicts unavailable' });
    return response.json(riskyLane('meme', data, normalizeRisk(request.query.risk)));
  });
  const priceVerdictsPath = process.env.PRICE_VERDICTS_PATH
    ?? fileURLToPath(new URL('../../price-lane/out/verdicts.json', import.meta.url));
  const oraclePath = process.env.ORACLE_PATH
    ?? fileURLToPath(new URL('../../oracle/out/oracle.json', import.meta.url));
  app.get('/v1/price/verdicts', async (request, response) => {
    response.set('Cache-Control', 'no-store');
    const data = await readEthFile(priceVerdictsPath);
    if (!data) return response.status(503).json({ error: 'Price lane verdicts unavailable' });
    return sendLane(request, response, summaryView(riskyLane('price', data, normalizeRisk(request.query.risk)), request));
  });
  app.get('/v1/oracle', async (request, response) => {
    response.set('Cache-Control', 'no-store');
    const data = await readEthFile(oraclePath);
    if (!data) return response.status(503).json({ error: 'Oracle lane unavailable' });
    return response.json(riskyLane('oracle', data, normalizeRisk(request.query.risk)));
  });
  const defaultVerdictsPath = fileURLToPath(new URL('../../routes/out/routes.json', import.meta.url));
  app.get('/v1/routes', async (request, response) => {
    response.set('Cache-Control', 'no-store');
    const data = await readEthFile(verdictPath ?? defaultVerdictsPath);
    if (!Array.isArray(data)) return response.status(503).json({ error: 'Routes unavailable' });
    const summaries = data.map((route) => ({
      id: route.id,
      label: route.label,
      asset: route.asset,
      reason: route.reason,
      chain: route.chain,
      poolId: route.readings?.poolId ?? null,
      apr30: route.readings?.windows?.d30?.netVsHoldAprPct ?? null,
      apr60: route.readings?.windows?.d60?.netVsHoldAprPct ?? null,
    }));
    const filtered = applyRisk('routes', summaries, normalizeRisk(request.query.risk));
    return response.json({ count: filtered.rows.length, routes: filtered.rows, profile: filtered.profile, sizeScale: filtered.sizeScale });
  });

  // Paid full-lane endpoints (x402, idempotent replay via the same cache).
  function lanePaidRoute(path, filePath, lane) {
    app.get(path, async (request, response, next) => {
      const rawKey = request.headers['idempotency-key'];
      const idempotencyKey = typeof rawKey === 'string' && rawKey.length >= 1 && rawKey.length <= 128 ? rawKey : null;
      const cacheKey = idempotencyKey ? `${path}:lane:${idempotencyKey}` : null;
      if (cacheKey && idempotentCache.has(cacheKey)) {
        response.set('Cache-Control', 'no-store').set('HubX-Idempotent-Replay', 'true');
        return response.json(idempotentCache.get(cacheKey));
      }
      const data = await readEthFile(filePath);
      if (!data) return response.status(503).json({ error: 'Lane verdicts unavailable' });
      response.set('Cache-Control', 'no-store');
      const state = { asset: 'lane', path, response, requestTarget: request.originalUrl, cacheKey, result: { lane } };
      requests.run(state, next);
    }, paywall, async (_request, response) => {
      const state = requests.getStore();
      const data = await readEthFile(filePath);
      if (!data) return response.status(503).json({ error: 'Lane verdicts unavailable' });
      const result = { type: 'lane_verdicts', lane, network: PAYMENT_NETWORK, asOf: new Date().toISOString(), data };
      cacheResult(state.cacheKey, result);
      return response.json(result);
    });
  }
  lanePaidRoute('/v1/meme/full', memeVerdictsPath, 'meme');
  lanePaidRoute('/v1/price/full', priceVerdictsPath, 'price');

  // Paid natural-language ask: the model may only cite verdicts that exist
  // in the lane context; anything else degrades to a deterministic answer.
  const ASK_LABEL_RANK = { HOT: 0, HOT_STRETCHED: 0, TOP_PICK: 0, BUY_ZONE: 0, SHORT_ZONE: 0, SUPPLY: 1, UNTRUSTED: 2, AVOID: 2, COOLED: 3, EXTENDED_DOWN: 3, EXTENDED_UP: 3, WAIT: 4, NO_DATA: 6 };
  const ASK_GOOD = new Set(['HOT', 'HOT_STRETCHED', 'TOP_PICK', 'SUPPLY', 'BUY_ZONE', 'SHORT_ZONE']);
  const ASK_BAD = new Set(['AVOID', 'UNTRUSTED']);
  // Used only when the model is unavailable: answers the kind of question asked, from saved verdicts.
  function fallbackAnswer(question, context) {
    const items = [
      ...context.pools.map((pool) => ({ id: pool.id, asset: pool.pair, label: pool.verdict })),
      ...context.routes, ...context.eth, ...context.meme, ...context.price,
    ].filter((item) => item?.id);
    const seen = new Set();
    const unique = items.filter((item) => !seen.has(item.id) && seen.add(item.id));
    const list = (rows) => rows.slice(0, 5).map((row) => `${row.asset} (${row.label}) [${row.id}]`).join('; ');
    const lead = 'The AI model is unavailable right now, so this is the desk reading its saved verdicts directly.';
    const wantsAvoid = /avoid|don'?t|shouldn'?t|not buy|stay away|risk|scam|rug|dangerous|bad/i.test(question);
    if (wantsAvoid) {
      const bad = unique.filter((row) => ASK_BAD.has(row.label));
      if (bad.length) return `${lead} Stay away from: ${list(bad)}.`;
    }
    const good = unique.filter((row) => ASK_GOOD.has(row.label));
    if (good.length) return `${lead} What qualifies now: ${list(good)}.`;
    const waits = unique.filter((row) => row.label === 'WAIT');
    return waits.length ? `${lead} NOTHING_QUALIFIES right now. Closest: ${list(waits.slice(0, 3))}.` : `${lead} NOTHING_QUALIFIES right now.`;
  }

  async function buildAskContext() {
    const pools = await readPoolSummaries({ path: verdictPath }).catch(() => []);
    const routesRaw = await readEthFile(verdictPath ?? defaultVerdictsPath);
    const eth = await readEthFile(ethVerdictsPath);
    const meme = await readEthFile(memeVerdictsPath);
    const price = await readEthFile(priceVerdictsPath);
    const oracle = await readEthFile(oraclePath);
    // The model sees each lane's 25 strongest verdicts (picks first, warnings next, plain WAIT/NO_DATA last),
    // not the first 25 in file order. Names use the ticker when the lane writes "TICKER: reason".
    const shape = (items) => (Array.isArray(items) ? items : (items?.verdicts ?? []))
      .map((v, index) => ({ v, index, rank: ASK_LABEL_RANK[v.label] ?? 5 }))
      .sort((a, b) => a.rank - b.rank || a.index - b.index)
      .slice(0, 22)
      .map(({ v }) => {
        const reason = String(v.reason ?? '').split(' | ')[0];
        const tickerMatch = reason.match(/^([A-Za-z0-9$.\-]{1,15}):\s+/);
        return {
          id: v.id,
          asset: v.readings?.symbol || (tickerMatch ? tickerMatch[1] : v.asset),
          label: v.label,
          reason: (tickerMatch ? reason.slice(tickerMatch[0].length) : reason).slice(0, 100),
        };
      });
    const context = {
      pools: pools.map((pool) => ({ id: `lp-${pool.poolId}`, pair: pool.pair, verdict: pool.verdict, apr30: pool.apr30, reason: pool.reason })),
      routes: (Array.isArray(routesRaw) ? routesRaw : []).slice(0, 16)
        .map((route) => ({ id: route.id, asset: route.asset, label: route.label, reason: String(route.reason ?? '').slice(0, 160) })),
      eth: shape(eth),
      meme: shape(meme),
      price: shape(price),
      oracle: (Array.isArray(oracle?.pools) ? oracle.pools : []).slice(0, 10)
        .map((pool) => ({ pair: pool.pair, flag: pool.flag, divergencePct: pool.divergence_pct })),
    };
    const knownIds = new Set();
    for (const items of [context.pools, context.routes, context.eth, context.meme, context.price]) {
      for (const item of items) if (item?.id) knownIds.add(String(item.id));
    }
    const topPool = pools.find((pool) => pool.verdict === 'TOP_PICK') || pools[0];
    return {
      context,
      contextText: JSON.stringify(context).slice(0, 12000),
      knownIds,
      topPick: topPool ? `${topPool.pair} (${topPool.verdict}) — ${topPool.reason}` : null,
    };
  }

  async function defaultAskInference({ question, contextText }) {
    const operatorId = process.env.HEDERA_OPERATOR_ID;
    if (!HEDERA_ENTITY_ID.test(operatorId) || !process.env.HEDERA_OPERATOR_KEY) {
      throw new Error('Desk operator credentials unavailable for inference');
    }
    const callRhizo = () => buyX402Resource({
      signer: createClientHederaSigner(operatorId, PrivateKey.fromString(process.env.HEDERA_OPERATOR_KEY), { network: 'hedera:testnet' }),
      url: process.env.RHIZO_URL ?? 'https://api.rhizo.reza.dev/v1/chat/completions',
      method: 'POST',
      body: {
        model: process.env.RHIZO_MODEL ?? 'nvidia/nemotron-3.5-bolt',
        messages: [
          { role: 'system', content: 'You are HubX /ask, a paid analyst for an autonomous Hedera liquidity trader. Answer ONLY from the CONTEXT verdicts provided. Cite verdict ids exactly as given, e.g. [lp-0.0.3951117]. Never invent ids, pools, prices or returns. If nothing in context qualifies, say NOTHING_QUALIFIES and name the closest WAIT verdicts. Be concise (max 120 words).' },
          { role: 'user', content: `QUESTION: ${question}\n\nCONTEXT (JSON): ${contextText}` },
        ],
        max_tokens: 400,
      },
      network: 'hedera:testnet',
      asset: '0.0.429274',
      maxAmountAtomic: '10000',
      timeoutMs: 120000,
    });
    let bought;
    try {
      bought = await callRhizo();
    } catch (error) {
      if (!/429|502|503|timeout/i.test(error.message)) throw error;
      await new Promise((resolve) => setTimeout(resolve, 20000));
      bought = await callRhizo();
    }
    return {
      text: bought.resource?.choices?.[0]?.message?.content ?? '',
      amountAtomic: bought.amountAtomic,
      asset: bought.asset,
      settlement: bought.settlement,
    };
  }

  app.post('/ask', express.json({ limit: '32kb' }), async (request, response, next) => {
    const question = typeof request.body?.question === 'string' ? request.body.question.trim().slice(0, 500) : '';
    if (!question) return response.status(400).json({ error: 'Pass JSON {"question": "..."}' });
    const rawKey = request.headers['idempotency-key'];
    const idempotencyKey = typeof rawKey === 'string' && rawKey.length >= 1 && rawKey.length <= 128 ? rawKey : null;
    const cacheKey = idempotencyKey ? `/ask:lane:${idempotencyKey}` : null;
    if (cacheKey && idempotentCache.has(cacheKey)) {
      response.set('Cache-Control', 'no-store').set('HubX-Idempotent-Replay', 'true');
      return response.json(idempotentCache.get(cacheKey));
    }
    response.set('Cache-Control', 'no-store');
    const state = { asset: 'question', path: '/ask', response, requestTarget: request.originalUrl, cacheKey, question, result: { question } };
    return requests.run(state, next);
  }, paywall, async (_request, response) => {
    const state = requests.getStore();
    try {
      const { context, contextText, knownIds, topPick } = await buildAskContext();
      let answer = null;
      let modelUsed = false;
      let inferenceCost = null;
      try {
        const bought = askInferenceFn
          ? await askInferenceFn({ question: state.question, contextText })
          : await defaultAskInference({ question: state.question, contextText });
        answer = String(bought.text ?? '').trim().slice(0, 2000) || null;
        modelUsed = answer !== null;
        if (answer && bought.settlement?.transaction) {
          inferenceCost = { amountAtomic: bought.amountAtomic, asset: bought.asset, transaction: bought.settlement.transaction };
          try {
            await logLedger({
              type: 'cost_out',
              details: {
                actor: 'hubx-desk',
                kind: 'inference_purchase',
                provider: 'rhizo',
                purpose: 'ask',
                amountAtomic: bought.amountAtomic,
                asset: bought.asset,
                paymentTransaction: bought.settlement.transaction,
              },
            });
          } catch (costError) {
            console.error(JSON.stringify({ inferenceCostStatus: 'unconfirmed', error: costError.message }));
          }
        }
      } catch {
        answer = null;
      }
      if (!answer) {
        answer = fallbackAnswer(state.question, context);
      }
      const citations = [...knownIds].filter((id) => answer.includes(id));
      const result = {
        type: 'ask',
        question: state.question,
        answer,
        citations,
        modelUsed,
        inferenceCost,
        asOf: new Date().toISOString(),
      };
      cacheResult(state.cacheKey, result);
      return response.json(result);
    } catch (error) {
      console.error(`HubX ask: ${error.message}`);
      return response.status(503).json({ error: 'Ask unavailable' });
    }
  });

  async function readLaneBoard(lane, risk = 'balanced') {
    const paths = { eth: ethVerdictsPath, meme: memeVerdictsPath, price: priceVerdictsPath, oracle: oraclePath };
    const data = await readEthFile(paths[lane]);
    if (!data) return null;
    if (lane === 'oracle') {
      const pools = applyRisk('oracle', Array.isArray(data.pools) ? data.pools : [], risk).rows;
      return {
        lane,
        generatedAt: data.generated_at ?? null,
        count: pools.length,
        rows: pools.slice(0, 50).map((pool) => ({
          asset: pool.pair || pool.pool_id || '—',
          label: pool.flag || '—',
          reason: pool.reason || '—',
          action: pool.divergence_pct == null ? '—' : `${pool.divergence_pct}% divergence`,
        })),
      };
    }
    const items = Array.isArray(data) ? data : (data.verdicts ?? []);
    return {
      lane,
      generatedAt: data.generated_at ?? null,
      count: items.length,
      rows: items.slice(0, 50).map((verdict) => ({
        asset: verdict.readings?.symbol || verdict.asset || verdict.id || '—',
        label: verdict.label || '—',
        reason: verdict.reason || '—',
        action: verdict.action == null ? '—' : (typeof verdict.action === 'string' ? verdict.action : (verdict.action.line || verdict.action.type || '—')),
      })),
    };
  }

  // Agent discovery: A2A-style agent card + MCP tools (free summaries;
  // the full verdict evidence remains the paid x402 REST endpoint).
  let erc8004 = null;
  try {
    erc8004 = JSON.parse(readFileSync(new URL('../../agent-registration.json', import.meta.url), 'utf8'));
  } catch { /* identity not registered yet */ }
  const mirrorBase = PAYMENT_NETWORK === 'hedera:mainnet'
    ? 'https://mainnet-public.mirrornode.hedera.com/api/v1'
    : 'https://testnet.mirrornode.hedera.com/api/v1';
  async function readLedgerEvents() {
    const events = [];
    let nextUrl = `${mirrorBase}/topics/${topicId}/messages?limit=100&order=desc`;
    for (let page = 0; page < 4 && nextUrl; page++) {
      const response = await fetch(nextUrl);
      if (!response.ok) throw new Error(`Mirror Node topic read failed: HTTP ${response.status}`);
      const body = await response.json();
      for (const message of body.messages ?? []) {
        try { events.push(JSON.parse(Buffer.from(message.message, 'base64').toString('utf8'))); } catch { /* skip malformed */ }
      }
      const next = body.links?.next;
      nextUrl = next ? new URL(next, mirrorBase).href : null;
    }
    return events;
  }
  async function readBooks() {
    return { topicId, ...aggregateBooks(await readLedgerEvents()) };
  }
  app.get('/ledger/summary', async (_request, response) => {
    response.set('Cache-Control', 'no-store');
    try {
      const events = await readLedgerEvents();
      return response.json({ topicId, days: aggregateDaily(events), totals: aggregateBooks(events) });
    } catch (error) {
      console.error(`HubX ledger summary: ${error.message}`);
      return response.status(503).json({ error: 'Ledger summary unavailable' });
    }
  });
  // Live in-browser agent demo: a judge clicks once, the desk's own trader
  // wallet buys a verdict (x402), buys an LLM rationale (Rhizo x402), passes
  // deterministic guardrails and executes a testnet swap — every step booked
  // to HCS by the normal sale/agent paths. Testnet only, rate-limited, and
  // capped per UTC day (persisted across restarts) so a public button cannot drain the demo wallet.
  const DEMO_COOLDOWN_MS = 90_000;
  const DEMO_MAX_RUNS = 15;
  const demoBudgetPath = process.env.HUBX_DEMO_STATE_PATH
    ?? fileURLToPath(new URL('../../.demo-state.json', import.meta.url));
  const demoState = { running: false, done: false, error: null, result: null, lines: [], ...loadDemoBudget(demoBudgetPath) };
  const demoStatus = () => ({
    running: demoState.running, done: demoState.done, error: demoState.error,
    result: demoState.result, lines: demoState.lines, runsUsed: demoState.runCount,
    runsLimit: DEMO_MAX_RUNS, resetsAt: nextUtcMidnight(Date.now()),
  });
  const saveDemoState = () => {
    try { saveDemoBudget(demoBudgetPath, demoState); }
    catch (error) { console.error(`HubX demo budget not saved: ${error.message}`); }
  };
  const hcsMessageLinks = (sequences) => (sequences ?? [])
    .filter((sequence) => sequence !== undefined && sequence !== null)
    .map((sequence) => `${mirrorBase}/topics/${topicId}/messages/${sequence}`);
  // The last executed trade and guardrail refusal, with links, for visitors
  // who hit the daily limit.
  const recordedRun = () => ({
    executed: demoState.lastExecuted ? {
      ...demoState.lastExecuted,
      swapLink: demoState.lastExecuted.swapTransactionId ? hashScanTransaction(demoState.lastExecuted.swapTransactionId) : null,
      hcsLinks: hcsMessageLinks(demoState.lastExecuted.sequences),
    } : null,
    refusal: demoState.lastRefusal ? {
      ...demoState.lastRefusal,
      hcsLinks: hcsMessageLinks(demoState.lastRefusal.sequences),
    } : null,
    hcsTopic: `https://hashscan.io/testnet/topic/${topicId}`,
  });

  async function executeDemoRun({ buyerId, buyerKey }) {
    const push = (line) => { demoState.lines.push(line); };
    const signer = createClientHederaSigner(buyerId, buyerKey, { network: PAYMENT_NETWORK });
    const buyerClient = Client.forTestnet().setOperator(buyerId, buyerKey);
    let budgetHbar = 0.25;
    const rules = { minLiquidityUsd: 100000, maxLossPct: 5 };
    const readTreasury = async () => {
      const info = await new AccountInfoQuery().setAccountId(buyerId).execute(buyerClient);
      return Number(info.balance.toTinybars()) / 1e8;
    };
    try {
      push(`Identity: ${process.env.HUBX_ENS_NAME ?? 'hubxdesk.eth'} — ENS records carry endpoint + payment preferences (verified in ENS.md)`);
      const treasuryNow = await readTreasury().catch(() => null);
      if (treasuryNow) budgetHbar = Math.min(0.5, treasuryNow * 0.07);
      push(`Treasury ${treasuryNow ? `${treasuryNow.toFixed(2)} HBAR` : 'unavailable'} → demo budget ${budgetHbar.toFixed(3)} HBAR (guardrail cap: 10% of treasury)`);
      const summaries = await readPoolSummaries({ path: verdictPath });
      const candidates = summaries
        .filter((pool) => (pool.verdict === 'TOP_PICK' || pool.verdict === 'SUPPLY')
          && (pool.liquidityUsd ?? 0) >= rules.minLiquidityUsd && pool.apr30 !== null)
        .sort((a, b) => b.apr30 - a.apr30);
      const pick = candidates[0];
      const blocked = summaries.find((pool) => pool.verdict === 'AVOID');
      if (!pick) throw new Error('No conservative candidate qualifies right now');
      push(`Client rules (≥$100k liquidity, ≤5% max loss) → picked ${pick.pair} (${pick.verdict}, ${pick.apr30.toFixed(2)}% 30d APR)`);
      const buyInference = async ({ poolId, verdict, reason, asset }) => {
        push('Buying LLM rationale (Rhizo, x402)…');
        const model = process.env.RHIZO_MODEL ?? 'nvidia/nemotron-3.5-bolt';
        const callRhizo = () => buyX402Resource({
          signer,
          method: 'POST',
          url: process.env.RHIZO_URL ?? 'https://api.rhizo.reza.dev/v1/chat/completions',
          body: {
            model,
            messages: buildInferencePrompt({ poolId, verdict, reason, asset, budgetHbar, maxLossPct: rules.maxLossPct }),
            max_tokens: 120,
          },
          network: PAYMENT_NETWORK,
          asset: PAYMENT_ASSET,
          maxAmountAtomic: process.env.RHIZO_MAX_ATOMIC ?? '10000',
          timeoutMs: 120000,
        });
        let bought;
        try { bought = await callRhizo(); } catch (error) {
          if (!/502|503|timeout/i.test(error.message)) throw error;
          bought = await callRhizo();
        }
        const parsed = parseLlmAction(bought.resource?.choices?.[0]?.message?.content ?? '');
        return {
          model,
          text: bought.resource?.choices?.[0]?.message?.content ?? '',
          ...parsed,
          // Client budget is a hard bound on the model's proposal; the
          // deterministic guardrail cap in decide() still has final say.
          llmAmountHbar: parsed.llmAmountHbar != null ? Math.min(parsed.llmAmountHbar, budgetHbar) : parsed.llmAmountHbar,
          amountAtomic: bought.amountAtomic,
          asset: bought.asset,
          settlement: bought.settlement,
        };
      };
      const shared = {
        requestedHbar: budgetHbar,
        buyVerdictFn: (asset) => {
          push(`Buying verdict ${asset} — 402 → settle 0.01 USDC via x402…`);
          return buyVerdict(asset, { signer, recipientId: payTo, port: Number(process.env.PORT ?? 3000), origin });
        },
        getTreasuryHbar: readTreasury,
        executeSwap: (hbarAmount) => {
          push(`Guardrails passed — executing testnet swap (${hbarAmount} HBAR)…`);
          // SDK balance reads (consensus nodes) — pilot egress blocks Mirror REST.
          const readBalances = async (accountId) => {
            const info = await new AccountInfoQuery().setAccountId(accountId).execute(buyerClient);
            const rels = info.tokenRelationships;
            let rel = null;
            try { rel = rels?._map?.get?.(PAYMENT_ASSET) ?? rels?.get?.(PAYMENT_ASSET) ?? null; } catch { rel = null; }
            return {
              hbarTinybars: BigInt(info.balance.toTinybars().toString()),
              usdcRaw: rel ? BigInt(rel.balance.toString()) : 0n,
            };
          };
          const isAssociated = async (accountId) => {
            const info = await new AccountInfoQuery().setAccountId(accountId).execute(buyerClient);
            const rels = info.tokenRelationships;
            try { return !!(rels?._map?.get?.(TESTNET_V2.poolUsdcId) ?? rels?.get?.(TESTNET_V2.poolUsdcId)); } catch { return false; }
          };
          return executeTestnetSwap({ client: buyerClient, buyerId, hbarAmount, readBalances, isAssociated });
        },
        logLedger,
      };
      const pickedRun = await runAgent({ poolId: pick.poolId, ...shared, buyInference });
      push(`Decision: ${pickedRun.decision.action} — ${pickedRun.decision.reason}`);
      if (pickedRun.swap) push(`Swap ${pickedRun.swap.status}: ${pickedRun.swap.transactionId}`);
      if (pickedRun.swapError) push(`Swap failed: ${pickedRun.swapError}`);
      if (pickedRun.inferenceError) push(`LLM rationale unavailable (${pickedRun.inferenceError}) — deterministic path continued`);
      let blockedRun = null;
      if (blocked) {
        push(`Guardrail demo: evaluating ${blocked.pair} (${blocked.verdict})…`);
        const { buyInference: _omit, ...sharedNoInference } = shared;
        blockedRun = await runAgent({ poolId: blocked.poolId, ...sharedNoInference });
        push(`Blocked: ${blockedRun.decision.action} / ${blockedRun.decision.reason} — booked to HCS, no trade executed.`);
      }
      demoState.result = {
        pick: { pair: pick.pair, verdict: pick.verdict, poolId: pick.poolId },
        decision: pickedRun.decision,
        swap: pickedRun.swap ? { status: pickedRun.swap.status, transactionId: pickedRun.swap.transactionId } : null,
        swapError: pickedRun.swapError ?? null,
        blocked: blockedRun ? { pair: blocked.pair, decision: blockedRun.decision } : null,
        sequences: [...pickedRun.ledgerSequences, ...(blockedRun?.ledgerSequences ?? [])],
      };
      const at = new Date().toISOString();
      if (pickedRun.swap?.status === 'SUCCESS') {
        demoState.lastExecuted = {
          at, pair: pick.pair, verdict: pick.verdict, decision: pickedRun.decision.reason,
          swapTransactionId: pickedRun.swap.transactionId, sequences: pickedRun.ledgerSequences ?? [],
        };
      }
      if (blockedRun && blockedRun.decision.action === 'reject') {
        demoState.lastRefusal = {
          at, pair: blocked.pair, verdict: blocked.verdict, decision: blockedRun.decision.reason,
          sequences: blockedRun.ledgerSequences ?? [],
        };
      }
      saveDemoState();
      push('Done — Ledger books below now include this run (HCS).');
    } finally {
      buyerClient.close();
    }
  }

  app.post('/demo/run', async (_request, response) => {
    response.set('Cache-Control', 'no-store');
    if (PAYMENT_NETWORK !== 'hedera:testnet') {
      return response.status(403).json({ error: 'Live demo runs on testnet only' });
    }
    const buyerId = process.env.HEDERA_BUYER_ID;
    if (!HEDERA_ENTITY_ID.test(buyerId ?? '') || !process.env.HEDERA_BUYER_KEY) {
      return response.status(503).json({ error: 'Demo buyer not configured on this desk' });
    }
    if (demoState.running) return response.status(409).json({ error: 'Demo already running', status: demoStatus() });
    if (rollDemoDay(demoState)) saveDemoState();
    if (demoState.runCount >= DEMO_MAX_RUNS) {
      return response.status(429).json({
        error: 'Demo limit reached for today. It resets at 00:00 UTC. Here is a recorded run.',
        limitReached: true, resetsAt: nextUtcMidnight(Date.now()), recordedRun: recordedRun(), status: demoStatus(),
      });
    }
    const waitMs = DEMO_COOLDOWN_MS - (Date.now() - demoState.lastRunAt);
    if (demoState.lastRunAt && waitMs > 0) {
      return response.status(429).json({ error: `Demo cooldown — try again in ${Math.ceil(waitMs / 1000)}s`, status: demoStatus() });
    }
    let buyerKey;
    try { buyerKey = PrivateKey.fromString(process.env.HEDERA_BUYER_KEY); }
    catch { return response.status(503).json({ error: 'Demo buyer not configured on this desk' }); }
    demoState.running = true;
    demoState.done = false;
    demoState.error = null;
    demoState.result = null;
    demoState.lines = [];
    demoState.lastRunAt = Date.now();
    demoState.runCount++;
    saveDemoState();
    executeDemoRun({ buyerId, buyerKey })
      .catch((error) => { demoState.error = error.message; console.error(`HubX demo run: ${error.message}`); })
      .finally(() => { demoState.running = false; demoState.done = true; });
    return response.status(202).json({ started: true, status: demoStatus() });
  });

  app.get('/demo/status', (_request, response) => {
    response.set('Cache-Control', 'no-store');
    if (!demoState.running && rollDemoDay(demoState)) saveDemoState();
    return response.json(demoStatus());
  });

  app.get('/docs', async (_request, response) => {
    response.set('Cache-Control', 'no-store');
    try {
      const readmePath = fileURLToPath(new URL('../../README.md', import.meta.url));
      const markdown = await readJsonFile(readmePath, 'utf8');
      return response.type('text/markdown; charset=utf-8').send(markdown);
    } catch (error) {
      console.error(`HubX docs: ${error.message}`);
      return response.status(503).json({ error: 'Docs unavailable' });
    }
  });
  // h402 marketplace ownership challenge: plain text, challenge on its own line.
  app.get('/.well-known/market-challenge', (_request, response) => {
    const challenge = process.env.H402_MARKET_CHALLENGE;
    if (!challenge) return response.status(503).json({ error: 'Market challenge not configured' });
    response.set('Cache-Control', 'no-store');
    return response.type('text/plain; charset=utf-8').send(`${challenge}\n`);
  });

  app.get('/.well-known/agent.json', (request, response) => {
    const base = origin ?? `http://${request.headers.host}`;
    response.json({
      name: 'HubX',
      description: 'Market desk for agents on Hedera: evidence-backed SaucerSwap pool verdicts (TOP_PICK/SUPPLY/WAIT/AVOID) scored from 60 days of swaps, fees, IL, LARI rewards, and token trust against native staking. Trader agent executes under guardrails; all steps logged to HCS.',
      url: base,
      preferredTransport: 'HTTP',
      protocolVersion: '0.3.0',
      skills: [{
        id: 'pool-verdict',
        name: 'SaucerSwap pool verdict',
        description: 'Full verdict and scoring evidence for one Hedera liquidity pool, paid per call via x402.',
        tags: ['hedera', 'defi', 'saucerswap', 'x402', 'liquidity'],
      }],
      endpoints: {
        rest: { verdict: `${base}${VERDICT_PATH}`, market: `${base}${MARKET_PATH}`, pools: `${base}/v1/pools`, routes: `${base}/v1/routes`, ask: `${base}/ask`, ledgerSummary: `${base}/ledger/summary`, ethVerdicts: `${base}/v1/eth/verdicts`, ethLeaderboards: `${base}/v1/eth/leaderboards`, memeVerdicts: `${base}/v1/meme/verdicts`, memeFull: `${base}/v1/meme/full`, priceVerdicts: `${base}/v1/price/verdicts`, priceFull: `${base}/v1/price/full`, oracle: `${base}/v1/oracle` },
        mcp: `${base}/mcp`,
      },
      payments: { scheme: 'exact', network: PAYMENT_NETWORK, asset: PAYMENT_ASSET, priceAtomic: BRIEF_PRICE_ATOMIC, idempotency: { header: 'Idempotency-Key', replay: 'settled responses replay without a second charge' } },
      ledger: { network: PAYMENT_NETWORK, topicId },
      ...(erc8004 ? { erc8004: { chainId: erc8004.chainId, registry: erc8004.registry, agentId: erc8004.agentId } } : {}),
      ens: process.env.HUBX_ENS_NAME ?? null,
    });
  });
  app.post('/mcp', express.json({ limit: '64kb' }), async (request, response) => {
    try {
      const out = await handleMcp(request.body, {
        readPools: () => readPoolSummaries({ path: verdictPath }),
        readBooks,
        readLane: readLaneBoard,
      });
      if (out === null) return response.status(204).end();
      return response.json(out);
    } catch (error) {
      console.error(`HubX mcp: ${error.message}`);
      return response.status(500).json({ jsonrpc: '2.0', id: request.body?.id ?? null, error: { code: -32603, message: error.message } });
    }
  });
  // Idempotency replay (Shopper-verified pattern): a settled response is
  // stored per Idempotency-Key and replayed on retry instead of charging
  // the buyer a second time. In-memory, single-instance by design.
  const idempotentCache = new Map();
  function cacheResult(cacheKey, result) {
    if (!cacheKey || !result) return;
    if (idempotentCache.size > 500) idempotentCache.delete(idempotentCache.keys().next().value);
    idempotentCache.set(cacheKey, result);
  }
  function paidRoute(path, queryKey, entity, getResult, { preload = false } = {}) {
    app.get(path, async (request, response, next) => {
      if (request.method !== 'GET') return response.set('Allow', 'GET').status(405).end();
      const asset = request.query[queryKey];
      if (typeof asset !== 'string' || !HEDERA_ENTITY_ID.test(asset)) {
        return response.status(400).json({ error: `Pass one Hedera ${entity} ID as ${queryKey}` });
      }
      response.set('Cache-Control', 'no-store');
      const rawKey = request.headers['idempotency-key'];
      const idempotencyKey = typeof rawKey === 'string' && rawKey.length >= 1 && rawKey.length <= 128 ? rawKey : null;
      const cacheKey = idempotencyKey ? `${path}:${asset}:${idempotencyKey}` : null;
      if (cacheKey && idempotentCache.has(cacheKey)) {
        response.set('HubX-Idempotent-Replay', 'true');
        return response.json(idempotentCache.get(cacheKey));
      }
      const state = { asset, path, response, requestTarget: request.originalUrl, cacheKey };
      if (preload) {
        try {
          state.result = await getResult(asset);
          if (!state.result) return response.status(404).json({ error: 'No verdict for this pool' });
        } catch (error) {
          console.error(`HubX ${path}: ${error.message}`);
          return response.status(503).json({ error: 'Pool verdicts unavailable' });
        }
      }
      requests.run(state, next);
    }, paywall, async (_request, response) => {
      const state = requests.getStore();
      try {
        state.result ??= await getResult(state.asset);
        cacheResult(state.cacheKey, state.result);
        response.json(state.result);
      } catch (error) {
        console.error(`HubX ${path}: ${error.message}`);
        response.status(503).json({ error: 'Market data unavailable' });
      }
    });
  }
  paidRoute(MARKET_PATH, 'tokenId', 'token', (tokenId) => readMarketBrief(tokenId, { network: PAYMENT_NETWORK === 'hedera:mainnet' ? 'mainnet' : 'testnet' }));
  paidRoute(VERDICT_PATH, 'asset', 'pool', async (asset) => {
    const route = await readPoolVerdict(asset, { path: verdictPath });
    if (!route) return null;
    return {
      type: 'verdict',
      asset,
      network: PAYMENT_NETWORK,
      marketNetwork: 'mainnet',
      verdict: route.label,
      asOf: route.ts,
      oracleCheck: await readHbarUsdComparison(route),
      route,
    };
  }, { preload: true });
  return app;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    start();
  } catch (error) {
    console.error(`HubX desk: ${error.message}`);
    process.exitCode = 1;
  }
}
