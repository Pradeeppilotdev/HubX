import { randomUUID } from 'node:crypto';
import { x402Client, x402HTTPClient } from '@x402/core/client';
import { ExactHederaScheme } from '@x402/hedera/exact/client';
import { HEDERA_ENTITY_ID } from './brief.js';
import { hashScanTransaction } from './ledger.js';
import { BRIEF_PRICE_ATOMIC, MARKET_PATH, PAYMENT_NETWORK, requireHttpsOrigin, PAYMENT_ASSET, VERDICT_PATH } from './offer.js';

export function buyMarketBrief(tokenId, options) {
  return buyDeskResource(tokenId, MARKET_PATH, 'tokenId', options);
}

export function buyVerdict(asset, options) {
  return buyDeskResource(asset, VERDICT_PATH, 'asset', options);
}

async function buyDeskResource(tokenId, path, queryKey, {
  signer, recipientId, port = 3000, origin, fetchImpl = fetch,
}) {
  if (typeof tokenId !== 'string' || !HEDERA_ENTITY_ID.test(tokenId)) {
    throw new Error('Pass one Hedera token ID');
  }
  if (!HEDERA_ENTITY_ID.test(recipientId) || !HEDERA_ENTITY_ID.test(signer?.accountId)) {
    throw new Error('Configure a Hedera buyer and expected payment recipient');
  }
  if (signer.accountId === recipientId) throw new Error('Use a testnet buyer account separate from the seller');
  if (origin === undefined && (!Number.isInteger(port) || port < 1 || port > 65535)) {
    throw new Error('Use a valid local desk port');
  }

  const url = new URL(path, origin === undefined ? `http://127.0.0.1:${port}` : requireHttpsOrigin(origin));
  url.searchParams.set(queryKey, tokenId);
  const http = new x402HTTPClient(new x402Client().register(PAYMENT_NETWORK, new ExactHederaScheme(signer)));
  const idempotencyKey = process.env.HUBX_IDEMPOTENCY_KEY || randomUUID();
  const get = (headers = {}) => fetchImpl(url, {
    headers: { Accept: 'application/json', 'Idempotency-Key': idempotencyKey, ...headers },
    redirect: 'error',
    signal: AbortSignal.timeout(45_000),
  });
  const challenge = await get();
  await challenge.body?.cancel();
  if (challenge.status !== 402) {
    throw new Error(`Expected HTTP 402 from the desk, received ${challenge.status}`);
  }
  const required = http.getPaymentRequiredResponse((name) => challenge.headers.get(name));
  if (required.x402Version !== 2 || required.resource?.url !== url.href) {
    throw new Error('The payment challenge does not match this request');
  }
  const offer = required.accepts?.find((candidate) => {
    const { feePayer, assetTransferMethod = 'cryptoTransfer', splits } = candidate.extra ?? {};
    return candidate.scheme === 'exact'
      && candidate.network === PAYMENT_NETWORK
      && candidate.asset === PAYMENT_ASSET
      && candidate.amount === BRIEF_PRICE_ATOMIC
      && candidate.payTo === recipientId
      && HEDERA_ENTITY_ID.test(feePayer)
      && feePayer !== signer.accountId
      && assetTransferMethod === 'cryptoTransfer'
      && (splits == null || (Array.isArray(splits) && splits.length === 0));
  });
  if (!offer) throw new Error('The desk did not offer the expected 0.01 USDC payment');

  const payment = await http.createPaymentPayload({ ...required, accepts: [offer] });
  let paid;
  try {
    paid = await get(http.encodePaymentSignatureHeader(payment));
  } catch (error) {
    throw new Error('The paid request did not return. Check the desk logs before trying again.', { cause: error });
  }
  if (!paid.headers.has('payment-response')) {
    await paid.body?.cancel();
    throw new Error(`HTTP ${paid.status} after signing, with no settlement receipt. Check the desk logs before trying again.`);
  }
  const settlement = http.getPaymentSettleResponse((name) => paid.headers.get(name));
  if (settlement.success !== true || settlement.network !== PAYMENT_NETWORK || !settlement.transaction
    || (settlement.amount !== undefined && settlement.amount !== BRIEF_PRICE_ATOMIC)) {
    await paid.body?.cancel();
    const detail = settlement.transaction ? ` Transaction reported: ${settlement.transaction}.` : '';
    throw new Error(`The desk did not confirm the expected settlement.${detail} Check the desk logs before trying again.`);
  }
  if (!paid.ok) {
    await paid.body?.cancel();
    throw new Error(`Payment ${settlement.transaction} settled, but HubX returned HTTP ${paid.status}`);
  }
  const resource = await paid.json().catch((error) => {
    throw new Error(`Payment ${settlement.transaction} settled, but the response was not valid JSON`, { cause: error });
  });
  const matches = path === VERDICT_PATH
    ? resource?.type === 'verdict' && resource.asset === tokenId && resource.network === PAYMENT_NETWORK
    : resource?.type === 'market_brief' && resource.token?.id === tokenId;
  if (!matches) {
    throw new Error(`Payment ${settlement.transaction} settled, but the response did not match the requested token`);
  }
  return {
    [path === VERDICT_PATH ? 'verdict' : 'brief']: resource,
    settlement,
    idempotencyKey,
    hashScanPayment: hashScanTransaction(settlement.transaction),
    ledger: {
      hashScanMessageTransaction: paid.headers.get('hubx-ledger-transaction'),
      hashScanTopic: paid.headers.get('hubx-ledger-topic'),
      sequence: paid.headers.get('hubx-ledger-sequence'),
      message: paid.headers.get('hubx-ledger-message'),
    },
  };
}
