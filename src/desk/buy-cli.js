import { parseArgs } from 'node:util';
import { createClientHederaSigner, PrivateKey } from '@x402/hedera';
import { HEDERA_ENTITY_ID } from './brief.js';
import { buyMarketBrief, buyVerdict } from './buy.js';
import { PAYMENT_NETWORK } from './offer.js';

function readBuyer() {
  const accountId = process.env.HEDERA_BUYER_ID;
  const key = process.env.HEDERA_BUYER_KEY;
  if (!HEDERA_ENTITY_ID.test(accountId)) throw new Error('Set HEDERA_BUYER_ID to a testnet account ID');
  if (!key) throw new Error('Set HEDERA_BUYER_KEY to the buyer’s testnet DER private key');
  try {
    return createClientHederaSigner(accountId, PrivateKey.fromString(key), { network: PAYMENT_NETWORK });
  } catch {
    throw new Error('Set HEDERA_BUYER_KEY to a valid testnet DER private key');
  }
}

try {
  const { values, positionals } = parseArgs({
    options: { verdict: { type: 'boolean' }, help: { type: 'boolean', short: 'h' } },
    allowPositionals: true,
  });
  if (values.help) {
    console.log('Usage: npm run desk:buy -- HEDERA_TOKEN_ID');
    console.log('       npm run desk:buy -- --verdict HEDERA_POOL_ID');
  } else {
    if (positionals.length !== 1) throw new Error(values.verdict ? 'Pass one Hedera pool ID' : 'Pass one Hedera token ID');
    const purchase = values.verdict ? buyVerdict : buyMarketBrief;
    const result = await purchase(positionals[0], {
      signer: readBuyer(),
      recipientId: process.env.HUBX_PAY_TO ?? process.env.HEDERA_OPERATOR_ID,
      port: Number(process.env.PORT ?? 3000),
      origin: process.env.HUBX_DESK_URL,
    });
    console.log(JSON.stringify(result, null, 2));
  }
} catch (error) {
  console.error(`HubX buyer: ${error.message}`);
  process.exitCode = 1;
}
