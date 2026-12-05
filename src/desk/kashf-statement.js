import { parseArgs } from 'node:util';
import { PrivateKey } from '@hiero-ledger/sdk';
import { createClientHederaSigner } from '@x402/hedera';
import { buyX402Resource } from './generic-buy.js';
import { HEDERA_ENTITY_ID } from './brief.js';

/**
 * Kashf statement of account (testnet): an independent attestation that
 * classifies every incoming payment to the subject account as external
 * revenue vs related-party/owner capital, with the hash anchored on HCS.
 * The subject account itself pays for its statement (their rule).
 */
try {
  const { values } = parseArgs({
    options: {
      account: { type: 'string' },
      from: { type: 'string', default: '2026-12-03T00:00:00Z' },
      to: { type: 'string', default: new Date().toISOString().replace(/\.\d+Z$/, 'Z') },
      help: { type: 'boolean', short: 'h' },
    },
  });
  if (values.help) {
    console.log('Usage: npm run desk:kashf-statement [-- --account 0.0.x] [--from <ISO>] [--to <ISO>]');
  } else {
    const account = values.account ?? process.env.HEDERA_OPERATOR_ID;
    if (!HEDERA_ENTITY_ID.test(account)) throw new Error('Set --account (or HEDERA_OPERATOR_ID) to the subject account');
    if (!process.env.HEDERA_OPERATOR_KEY) throw new Error('Set HEDERA_OPERATOR_KEY (the subject account pays for its own statement)');

    const base = process.env.KASHF_BASE ?? 'https://api.testnet.kashf.dev';
    const quoteUrl = `${base}/v1/quote?account=${account}&from=${encodeURIComponent(values.from)}&to=${encodeURIComponent(values.to)}&network=testnet`;
    const quote = await (await fetch(quoteUrl)).json();
    console.log('quote:', JSON.stringify(quote));

    const signer = createClientHederaSigner(account, PrivateKey.fromString(process.env.HEDERA_OPERATOR_KEY), { network: 'hedera:testnet' });
    const bought = await buyX402Resource({
      signer,
      url: `${base}/v1/statement`,
      method: 'POST',
      body: { account, from: values.from, to: values.to, network: 'testnet' },
      network: 'hedera:testnet',
      asset: '0.0.429274',
      maxAmountAtomic: '1000000',
      timeoutMs: 180000,
    });
    console.log(JSON.stringify({
      charged: bought.charged,
      settlement: bought.settlement?.transaction ?? null,
      amountAtomic: bought.amountAtomic,
      statement: bought.resource,
    }, null, 2));
  }
} catch (error) {
  console.error(`HubX Kashf statement: ${error.message}`);
  process.exitCode = 1;
}
