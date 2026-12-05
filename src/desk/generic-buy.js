import { randomUUID } from 'node:crypto';
import { x402Client, x402HTTPClient } from '@x402/core/client';
import { ExactHederaScheme } from '@x402/hedera/exact/client';
import { HEDERA_ENTITY_ID } from './brief.js';

/**
 * Generic x402 purchase against any Hedera seller (Rhizo inference,
 * ListReceipt reports, ...). Unlike the strict desk buyer, the caller
 * chooses network/asset and a hard spend cap; the challenge must match
 * them exactly or nothing is signed. Every attempt carries an
 * Idempotency-Key so a retry after a lost response cannot double-charge
 * against sellers that support replay.
 */
export async function buyX402Resource({
  signer, url, method = 'GET', body = null,
  network = 'hedera:testnet', asset = '0.0.429274', maxAmountAtomic = '10000',
  idempotencyKey = randomUUID(), fetchImpl = fetch, timeoutMs = 60000,
}) {
  const target = new URL(url);
  const client = new x402Client().register(network, new ExactHederaScheme(signer));
  client.setSpendControls({ allowedAssets: [{ network, asset, maxAmountPerPayment: maxAmountAtomic }] });
  const http = new x402HTTPClient(client);
  const payloadBody = body === null ? undefined : JSON.stringify(body);
  const request = (extraHeaders = {}) => fetchImpl(target, {
    method,
    headers: {
      Accept: 'application/json',
      'Idempotency-Key': idempotencyKey,
      ...(payloadBody ? { 'Content-Type': 'application/json' } : {}),
      ...extraHeaders,
    },
    body: payloadBody,
    redirect: 'error',
    signal: AbortSignal.timeout(timeoutMs),
  });

  const challenge = await request();
  if (challenge.status !== 402) {
    if (challenge.ok) {
      return { resource: await challenge.json(), settlement: null, charged: false, amountAtomic: '0', asset, idempotencyKey };
    }
    await challenge.body?.cancel();
    throw new Error(`Expected HTTP 402 from ${target.host}, received ${challenge.status}`);
  }
  const required = http.getPaymentRequiredResponse((name) => challenge.headers.get(name));
  await challenge.body?.cancel();

  const cap = BigInt(maxAmountAtomic);
  const candidate = (required.accepts ?? []).find((entry) => {
    let amount;
    try {
      amount = BigInt(entry.amount);
    } catch {
      return false;
    }
    return entry.scheme === 'exact'
      && entry.network === network
      && entry.asset === asset
      && amount <= cap
      && HEDERA_ENTITY_ID.test(entry.payTo ?? '');
  });
  if (!candidate) {
    throw new Error(`No acceptable ${network}/${asset} offer at or under ${maxAmountAtomic} atomic units from ${target.host}`);
  }

  const payment = await http.createPaymentPayload({ ...required, accepts: [candidate] });
  const paid = await request(http.encodePaymentSignatureHeader(payment));
  if (!paid.headers.has('payment-response')) {
    await paid.body?.cancel();
    throw new Error(`Paid request to ${target.host} returned HTTP ${paid.status} without a settlement receipt`);
  }
  const settlement = http.getPaymentSettleResponse((name) => paid.headers.get(name));
  if (settlement.success !== true || settlement.network !== network || !settlement.transaction) {
    await paid.body?.cancel();
    throw new Error(`Seller ${target.host} did not confirm settlement for the expected payment`);
  }
  if (!paid.ok) {
    await paid.body?.cancel();
    throw new Error(`Payment ${settlement.transaction} settled, but the resource returned HTTP ${paid.status}`);
  }
  const resource = await paid.json();
  return {
    resource,
    settlement,
    charged: true,
    amountAtomic: candidate.amount,
    asset: candidate.asset,
    payTo: candidate.payTo,
    idempotencyKey,
  };
}
