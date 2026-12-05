import { parseArgs } from 'node:util';
import { PrivateKey } from '@hiero-ledger/sdk';
import { createClientHederaSigner } from '@x402/hedera';
import { buyX402Resource } from './generic-buy.js';
import { HEDERA_ENTITY_ID } from './brief.js';

const UNIVERSAL_RESOLVER = '0xeEeEEEeE14D718C2B47D9923Deab1335E144EeEe';

async function paidByEndpoint() {
  if (process.env.PAIDBY_URL) return process.env.PAIDBY_URL;
  try {
    const { createPublicClient, http } = await import('viem');
    const { sepolia } = await import('viem/chains');
    const { getEnsText } = await import('viem/ens');
    const client = createPublicClient({ chain: sepolia, transport: http('https://ethereum-sepolia-rpc.publicnode.com') });
    const url = await getEnsText(client, { name: 'paidby.eth', key: 'paidby.api', universalResolverAddress: UNIVERSAL_RESOLVER });
    if (url) return url;
  } catch { /* fall through to the published tunnel URL */ }
  return 'https://stock-relevant-findlaw-peers.trycloudflare.com/verify';
}

/** PaidBy consent text (must match their checks.ts exactly). */
export function consentMessage({ subject, payments, project }) {
  return ['PaidBy verify v1', `subject:${subject}`, `payments:${[...payments].sort().join(',')}`, `project:${project}`].join('\n');
}

try {
  const { values } = parseArgs({
    options: {
      payments: { type: 'string' },
      subject: { type: 'string' },
      project: { type: 'string', default: 'https://github.com/Pradeeppilotdev/HubX' },
      help: { type: 'boolean', short: 'h' },
    },
  });
  if (values.help) {
    console.log('Usage: npm run desk:verify-revenue -- --payments <txId>[,<txId>...] [--subject 0.0.x]');
    console.log('Pays PaidBy (0.1 HBAR testnet) to attest on HCS whether the listed incoming');
    console.log('payments to the subject account came from outside payers (checks C1-C6).');
  } else if (!values.payments) {
    throw new Error('Pass --payments <txId>[,<txId>...]');
  } else {
    const subject = values.subject ?? process.env.HEDERA_OPERATOR_ID;
    if (!HEDERA_ENTITY_ID.test(subject)) throw new Error('Set --subject (or HEDERA_OPERATOR_ID) to the receiving account');
    if (!process.env.HEDERA_OPERATOR_KEY) throw new Error('Set HEDERA_OPERATOR_KEY (the subject account key signs the consent)');
    const payments = values.payments.split(',').map((entry) => entry.trim()).filter(Boolean);
    const operatorKey = PrivateKey.fromString(process.env.HEDERA_OPERATOR_KEY);
    const signature = Buffer.from(operatorKey.sign(Buffer.from(consentMessage({ subject, payments, project: values.project }), 'utf8'))).toString('hex');
    const signer = createClientHederaSigner(subject, operatorKey, { network: 'hedera:testnet' });
    const url = await paidByEndpoint();
    console.log(`PaidBy endpoint: ${url}`);
    const bought = await buyX402Resource({
      signer,
      url,
      method: 'POST',
      body: { subject, payments, project: values.project, signature },
      network: 'hedera:testnet',
      asset: '0.0.0',
      maxAmountAtomic: '20000000',
      timeoutMs: 120000,
    });
    console.log(JSON.stringify({
      charged: bought.charged,
      settlement: bought.settlement?.transaction ?? null,
      report: bought.resource,
    }, null, 2));
  }
} catch (error) {
  console.error(`HubX revenue verification: ${error.message}`);
  process.exitCode = 1;
}

