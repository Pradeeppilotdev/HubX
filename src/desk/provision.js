import { randomUUID } from 'node:crypto';
import { readFile, rename, unlink, writeFile } from 'node:fs/promises';
import { parseEnv } from 'node:util';
import {
  AccountCreateTransaction, Client, Hbar, PrivateKey, TopicCreateTransaction,
  TokenAssociateTransaction, TransactionId, TransactionReceiptQuery,
} from '@hiero-ledger/sdk';
import { HEDERA_ENTITY_ID } from './brief.js';
import { TESTNET_USDC } from './offer.js';
import { hashScanTransaction } from './ledger.js';

const envPath = '.env';

function parseKey(value, name) {
  if (!value) throw new Error(`Set ${name} in the local .env file`);
  try {
    return PrivateKey.fromString(value);
  } catch {
    throw new Error(`Set ${name} to a valid testnet DER key`);
  }
}

async function associate(client, accountId, key) {
  try {
    const transaction = new TokenAssociateTransaction()
      .setAccountId(accountId)
      .setTokenIds([TESTNET_USDC])
      .freezeWith(client);
    const response = await (await transaction.sign(key)).execute(client);
    await response.getReceipt(client);
  } catch (error) {
    if (error.status?.toString() !== 'TOKEN_ALREADY_ASSOCIATED_TO_ACCOUNT') throw error;
  }
}

async function provision() {
  let content;
  try {
    content = await readFile(envPath, 'utf8');
  } catch (error) {
    if (error.code === 'ENOENT') throw new Error('Create an ignored .env with your funded Hedera testnet operator ID and DER key');
    throw error;
  }
  const config = parseEnv(content);
  const operatorId = config.HEDERA_OPERATOR_ID;
  if (!HEDERA_ENTITY_ID.test(operatorId)) throw new Error('Set HEDERA_OPERATOR_ID to your funded testnet account ID in .env');
  const operatorKey = parseKey(config.HEDERA_OPERATOR_KEY, 'HEDERA_OPERATOR_KEY');
  const firstBuyerId = config.HEDERA_BUYER_ID;
  if (firstBuyerId && (!HEDERA_ENTITY_ID.test(firstBuyerId) || firstBuyerId === operatorId)) {
    throw new Error('HEDERA_BUYER_ID must be a second testnet account');
  }
  if (config.HEDERA_HCS_TOPIC_ID && !HEDERA_ENTITY_ID.test(config.HEDERA_HCS_TOPIC_ID)) {
    throw new Error('HEDERA_HCS_TOPIC_ID must be a Hedera topic ID');
  }
  const buyerKey = config.HEDERA_BUYER_KEY
    ? parseKey(config.HEDERA_BUYER_KEY, 'HEDERA_BUYER_KEY')
    : PrivateKey.generateED25519();
  if (!config.HEDERA_BUYER_KEY && (firstBuyerId || config.HUBX_PENDING_BUYER_TX)) {
    throw new Error('Restore the original HEDERA_BUYER_KEY in .env before resuming buyer setup');
  }

  async function saveConfig(updates) {
    const lines = content.trimEnd().split('\n')
      .filter((line) => !Object.keys(updates).some((key) => new RegExp(`^\\s*(?:export\\s+)?${key}\\s*=`).test(line)));
    const entries = Object.entries(updates).filter(([, value]) => value)
      .map(([key, value]) => `${key}=${value}`);
    const next = [...lines, ...entries].join('\n') + '\n';
    const temp = `${envPath}.${randomUUID()}.tmp`;
    try {
      await writeFile(temp, next, { mode: 0o600, flag: 'wx' });
      await rename(temp, envPath);
    } catch (error) {
      if (error.code !== 'EEXIST') await unlink(temp).catch(() => {});
      throw error;
    }
    content = next;
    Object.assign(config, updates);
  }

  const client = Client.forTestnet().setOperator(operatorId, operatorKey);
  async function createOnce(transaction, pendingName, resultName, receiptField) {
    if (config[resultName]) return config[resultName];
    let transactionId;
    if (config[pendingName]) {
      transactionId = TransactionId.fromString(config[pendingName]);
    } else {
      transactionId = TransactionId.generate(operatorId);
      await saveConfig({ [pendingName]: transactionId.toString() });
      console.log(`Testnet setup transaction: ${hashScanTransaction(transactionId.toString())}`);
      await transaction.setTransactionId(transactionId).execute(client);
    }
    const receipt = await new TransactionReceiptQuery().setTransactionId(transactionId).execute(client);
    const entity = receipt[receiptField]?.toString();
    if (!entity) throw new Error(`Setup receipt has no ${receiptField}`);
    await saveConfig({ [resultName]: entity, [pendingName]: '' });
    return entity;
  }

  try {
    await associate(client, operatorId, operatorKey);
    if (!config.HEDERA_BUYER_KEY) await saveConfig({ HEDERA_BUYER_KEY: buyerKey.toStringDer() });
    const topic = await createOnce(
      new TopicCreateTransaction().setTopicMemo('hubx-ledger').setSubmitKey(operatorKey.publicKey),
      'HUBX_PENDING_TOPIC_TX', 'HEDERA_HCS_TOPIC_ID', 'topicId',
    );
    const buyer = await createOnce(
      new AccountCreateTransaction().setKey(buyerKey.publicKey).setInitialBalance(new Hbar(2)),
      'HUBX_PENDING_BUYER_TX', 'HEDERA_BUYER_ID', 'accountId',
    );
    await associate(client, buyer, buyerKey);
    console.log(JSON.stringify({
      operatorId, buyerId: buyer, topicId: topic, testnetUsdc: TESTNET_USDC,
      hashScanTopic: `https://hashscan.io/testnet/topic/${topic}`,
    }, null, 2));
  } finally {
    client.close();
  }
}

try {
  await provision();
} catch (error) {
  const detail = error.status?.toString() ?? error.code ?? error.message;
  console.error(`HubX testnet setup: ${detail}`);
  process.exitCode = 1;
}
