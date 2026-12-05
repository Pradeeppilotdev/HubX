import { AsyncLocalStorage } from 'node:async_hooks';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { Client, PrivateKey } from '@hiero-ledger/sdk';
import { HTTPFacilitatorClient, x402HTTPResourceServer, x402ResourceServer } from '@x402/core/server';
import { paymentMiddlewareFromHTTPServer } from '@x402/express';
import { ExactHederaScheme } from '@x402/hedera/exact/server';
import express from 'express';
import { HEDERA_ENTITY_ID, makePaymentAudit, readMarketBrief } from './brief.js';
import { createLedgerLogger, hashScanTransaction } from './ledger.js';
import { readPoolSummaries, readPoolVerdict } from './verdict.js';
import { BRIEF_PRICE_ATOMIC, MARKET_PATH, PAYMENT_NETWORK, requireHttpsOrigin, TESTNET_USDC, VERDICT_PATH } from './offer.js';

const FACILITATOR_URL = 'https://x402.org/facilitator';
const publicDirectory = fileURLToPath(new URL('./public/', import.meta.url));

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
  if (process.env.HUBX_MARKET_NETWORK && process.env.HUBX_MARKET_NETWORK !== 'testnet') {
    throw new Error('The paid desk supports Hedera testnet only');
  }
  const port = Number(process.env.PORT ?? 3000);
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Set PORT to an available port number');

  const client = Client.forTestnet().setOperator(operatorId, readOperatorKey(process.env.HEDERA_OPERATOR_KEY));
  const logLedger = createLedgerLogger(client, topicId);
  const paymentServer = new x402ResourceServer(new HTTPFacilitatorClient({ url: FACILITATOR_URL }));
  paymentServer.register(PAYMENT_NETWORK, new ExactHederaScheme({
    defaultAssets: { [PAYMENT_NETWORK]: { asset: TESTNET_USDC, decimals: 6 } },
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

export function createDeskApp({ paymentServer, payTo, logLedger, topicId, verdictPath, publicOrigin }) {
  const origin = publicOrigin === undefined ? undefined : requireHttpsOrigin(publicOrigin);
  const requests = new AsyncLocalStorage();
  paymentServer.onAfterSettle(async (context) => {
    const state = requests.getStore();
    const transaction = context.result.transaction;
    let details;
    try {
      if (!state?.result || !context.result.success || !transaction) throw new Error('Missing settled HubX request');
      details = state.path === MARKET_PATH ? makePaymentAudit(context, state.result) : {
        asset: state.asset,
        verdict: state.result.verdict,
        verdictId: state.result.route.id,
        verdictAsOf: state.result.asOf,
        paymentNetwork: context.requirements.network,
        assetId: context.requirements.asset,
        amountAtomic: context.result.amount ?? context.requirements.amount,
        paymentTransaction: transaction,
      };
      const record = await logLedger({ type: 'call', details });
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
    price: { asset: TESTNET_USDC, amount: BRIEF_PRICE_ATOMIC },
  }];
  const httpServer = new x402HTTPResourceServer(paymentServer, {
    [`GET ${MARKET_PATH}`]: {
      accepts,
      description: 'A SaucerSwap market brief for one Hedera token',
      mimeType: 'application/json',
    },
    [`GET ${VERDICT_PATH}`]: {
      accepts,
      description: 'A HubX verdict for one Hedera liquidity pool',
      mimeType: 'application/json',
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
  app.get('/', (_request, response) => response.sendFile('index.html', { root: publicDirectory }));
  app.use('/desk-assets', express.static(publicDirectory, { index: false }));
  app.get('/v1/pools', async (_request, response) => {
    response.set('Cache-Control', 'no-store');
    try {
      const pools = await readPoolSummaries({ path: verdictPath });
      response.json({
        pools,
        offer: { path: VERDICT_PATH, amountAtomic: BRIEF_PRICE_ATOMIC, network: PAYMENT_NETWORK },
        ledger: { topicId, asset: TESTNET_USDC, network: PAYMENT_NETWORK },
      });
    } catch (error) {
      console.error(`HubX pools: ${error.message}`);
      response.status(503).json({ error: 'Pool verdicts unavailable' });
    }
  });
  function paidRoute(path, queryKey, entity, getResult, { preload = false } = {}) {
    app.get(path, async (request, response, next) => {
      if (request.method !== 'GET') return response.set('Allow', 'GET').status(405).end();
      const asset = request.query[queryKey];
      if (typeof asset !== 'string' || !HEDERA_ENTITY_ID.test(asset)) {
        return response.status(400).json({ error: `Pass one Hedera ${entity} ID as ${queryKey}` });
      }
      response.set('Cache-Control', 'no-store');
      const state = { asset, path, response, requestTarget: request.originalUrl };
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
        response.json(state.result);
      } catch (error) {
        console.error(`HubX ${path}: ${error.message}`);
        response.status(503).json({ error: 'Market data unavailable' });
      }
    });
  }
  paidRoute(MARKET_PATH, 'tokenId', 'token', (tokenId) => readMarketBrief(tokenId, { network: 'testnet' }));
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
