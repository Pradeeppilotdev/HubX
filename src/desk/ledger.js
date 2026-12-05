import { TopicMessageSubmitTransaction } from '@hiero-ledger/sdk';

import { PAYMENT_NETWORK } from './offer.js';

const ledgerTypes = new Set(['call', 'fee_in', 'cost_out', 'trade']);
const IS_MAINNET = PAYMENT_NETWORK === 'hedera:mainnet';
const hashScan = IS_MAINNET ? 'https://hashscan.io/mainnet' : 'https://hashscan.io/testnet';
const mirrorBase = IS_MAINNET
  ? 'https://mainnet-public.mirrornode.hedera.com/api/v1'
  : 'https://testnet.mirrornode.hedera.com/api/v1';

export function hashScanTransaction(transactionId) {
  const normalized = transactionId.replace(/^(\d+\.\d+\.\d+)@(\d+)\.(\d+)$/, '$1-$2-$3');
  return `${hashScan}/transaction/${encodeURIComponent(normalized)}`;
}

export function createLedgerLogger(client, topicId) {
  return async function logLedger({ type, ts = new Date().toISOString(), details }) {
    if (!ledgerTypes.has(type) || !Number.isFinite(Date.parse(ts))
      || !details || typeof details !== 'object' || Array.isArray(details)) {
      throw new Error('Provide a ledger event with a supported type, valid timestamp, and details');
    }
    const event = { type, ts, details };
    const message = JSON.stringify(event);
    if (Buffer.byteLength(message) > 1024) throw new Error('HCS ledger message exceeds 1024 bytes');
    const transaction = await new TopicMessageSubmitTransaction()
      .setTopicId(topicId)
      .setMessage(message)
      .execute(client);
    const receipt = await transaction.getReceipt(client);
    const sequence = receipt.topicSequenceNumber.toString();
    return {
      event,
      topicId,
      sequence,
      hashScanTopic: `${hashScan}/topic/${topicId}`,
      hashScanMessageTransaction: hashScanTransaction(transaction.transactionId.toString()),
      message: `${mirrorBase}/topics/${topicId}/messages/${sequence}`,
    };
  };
}
