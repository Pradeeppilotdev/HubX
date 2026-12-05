import { parseArgs } from 'node:util';
import { Client, PrivateKey } from '@hiero-ledger/sdk';
import { createClientHederaSigner } from '@x402/hedera';
import { executeTestnetSwap, readTreasuryHbar, runAgent } from './agent.js';
import { aggregateBooks } from './books.js';
import { buyVerdict } from './buy.js';
import { buyX402Resource } from './generic-buy.js';
import { HEDERA_ENTITY_ID } from './brief.js';
import { createLedgerLogger } from './ledger.js';
import { PAYMENT_NETWORK } from './offer.js';
import { readPoolVerdict } from './verdict.js';

const MIRROR = 'https://testnet.mirrornode.hedera.com/api/v1';

function readKey(name) {
  try {
    if (!process.env[name]) throw new Error();
    return PrivateKey.fromString(process.env[name]);
  } catch {
    throw new Error(`Set ${name} to a valid testnet DER private key`);
  }
}

async function readBooks(topicId) {
  const response = await fetch(`${MIRROR}/topics/${topicId}/messages?limit=100&order=desc`);
  if (!response.ok) throw new Error(`Mirror Node topic read failed: HTTP ${response.status}`);
  const body = await response.json();
  const events = (body.messages ?? []).map((message) => {
    try {
      return JSON.parse(Buffer.from(message.message, 'base64').toString('utf8'));
    } catch {
      return null;
    }
  }).filter(Boolean);
  return { topicId, ...aggregateBooks(events) };
}

try {
  const { values } = parseArgs({
    options: {
      verdict: { type: 'string' },
      amount: { type: 'string', default: '0.1' },
      'dry-run': { type: 'boolean', default: false },
      inference: { type: 'boolean', default: false },
      help: { type: 'boolean', short: 'h' },
    },
  });
  if (values.help) {
    console.log('Usage: npm run desk:agent -- --verdict <Hedera pool ID> [--amount <HBAR>] [--dry-run] [--inference]');
    console.log('  Live: pays 0.01 testnet USDC for the verdict, applies guardrails,');
    console.log('  executes a SaucerSwap V2 testnet swap on SUPPLY/TOP_PICK, logs all to HCS.');
    console.log('  --inference also buys a Rhizo model rationale over x402 (0.003 USDC) and logs it as cost_out.');
  } else if (!values.verdict) {
    throw new Error('Pass --verdict <Hedera pool ID>');
  } else if (!HEDERA_ENTITY_ID.test(values.verdict)) {
    throw new Error('Pass one Hedera pool ID as --verdict');
  } else {
    const requestedHbar = Number(values.amount);
    const buyerId = process.env.HEDERA_BUYER_ID;
    const getTreasuryHbar = () => (buyerId
      ? readTreasuryHbar({ accountId: buyerId })
      : Promise.resolve(10));

    if (values['dry-run']) {
      const result = await runAgent({
        poolId: values.verdict,
        requestedHbar,
        dryRun: true,
        readLocalVerdict: (poolId) => readPoolVerdict(poolId),
        getTreasuryHbar,
      });
      console.log(JSON.stringify({ ...result, treasuryNote: buyerId ? 'live mirror balance' : 'assumed 10 HBAR (no HEDERA_BUYER_ID set)' }, null, 2));
    } else {
      if (!HEDERA_ENTITY_ID.test(buyerId)) throw new Error('Set HEDERA_BUYER_ID to the trader testnet account');
      if (!HEDERA_ENTITY_ID.test(process.env.HEDERA_OPERATOR_ID)) throw new Error('Set HEDERA_OPERATOR_ID');
      if (!HEDERA_ENTITY_ID.test(process.env.HEDERA_HCS_TOPIC_ID)) throw new Error('Set HEDERA_HCS_TOPIC_ID');

      const buyerKey = readKey('HEDERA_BUYER_KEY');
      const signer = createClientHederaSigner(buyerId, buyerKey, { network: PAYMENT_NETWORK });
      const buyerClient = Client.forTestnet().setOperator(buyerId, buyerKey);
      const operatorClient = Client.forTestnet()
        .setOperator(process.env.HEDERA_OPERATOR_ID, readKey('HEDERA_OPERATOR_KEY'));
      try {
        const result = await runAgent({
          poolId: values.verdict,
          requestedHbar,
          buyVerdictFn: (asset) => buyVerdict(asset, {
            signer,
            recipientId: process.env.HUBX_PAY_TO ?? process.env.HEDERA_OPERATOR_ID,
            port: Number(process.env.PORT ?? 3000),
            origin: process.env.HUBX_DESK_URL,
          }),
          getTreasuryHbar,
          executeSwap: (hbarAmount) => executeTestnetSwap({ client: buyerClient, buyerId, hbarAmount }),
          logLedger: createLedgerLogger(operatorClient, process.env.HEDERA_HCS_TOPIC_ID),
          buyInference: values.inference ? async ({ poolId, verdict, reason, asset }) => {
            const model = process.env.RHIZO_MODEL ?? 'nvidia/nemotron-3.5-bolt';
            const callRhizo = () => buyX402Resource({
              signer,
              method: 'POST',
              url: process.env.RHIZO_URL ?? 'https://api.rhizo.reza.dev/v1/chat/completions',
              body: {
                model,
                messages: [
                  { role: 'system', content: 'You are a concise risk analyst for an autonomous Hedera liquidity trader. Answer in at most 2 sentences.' },
                  { role: 'user', content: `Pool ${asset} (${poolId}) verdict ${verdict}. Engine reason: ${reason}. Explain why an agent would ${verdict === 'AVOID' ? 'refuse' : 'supply'} and the main risk.` },
                ],
                max_tokens: 120,
              },
              network: 'hedera:testnet',
              asset: '0.0.429274',
              maxAmountAtomic: process.env.RHIZO_MAX_ATOMIC ?? '10000',
              timeoutMs: 120000,
            });
            let bought;
            try { bought = await callRhizo(); } catch (error) {
              if (!/502|503|timeout/i.test(error.message)) throw error;
              bought = await callRhizo();
            }
            return {
              model,
              text: bought.resource?.choices?.[0]?.message?.content ?? '',
              amountAtomic: bought.amountAtomic,
              asset: bought.asset,
              settlement: bought.settlement,
            };
          } : null,
        });
        let books = null;
        try {
          books = await readBooks(process.env.HEDERA_HCS_TOPIC_ID);
        } catch (error) {
          books = { error: error.message };
        }
        console.log(JSON.stringify({ ...result, books }, null, 2));
      } finally {
        buyerClient.close();
        operatorClient.close();
      }
    }
  }
} catch (error) {
  console.error(`HubX trader agent: ${error.message}`);
  process.exitCode = 1;
}
