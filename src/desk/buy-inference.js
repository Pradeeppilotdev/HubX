import { parseArgs } from 'node:util';
import { Client, PrivateKey } from '@hiero-ledger/sdk';
import { createClientHederaSigner } from '@x402/hedera';
import { buildInferencePrompt } from './agent.js';
import { buyX402Resource } from './generic-buy.js';
import { HEDERA_ENTITY_ID } from './brief.js';
import { createLedgerLogger } from './ledger.js';
import { readPoolVerdict } from './verdict.js';

/**
 * Desk-side paid input: the operator (desk) account — the same account that
 * receives customer verdict payments — buys a Rhizo model rationale for a
 * saved verdict and books it as cost_out on the HCS ledger. Same-account
 * earn/spend evidence for the Most Profitable Agent track.
 */
try {
  const { values } = parseArgs({
    options: {
      pool: { type: 'string', default: '0.0.3951117' },
      model: { type: 'string', default: process.env.RHIZO_MODEL ?? 'nvidia/nemotron-3.5-bolt' },
      help: { type: 'boolean', short: 'h' },
    },
  });
  if (values.help) {
    console.log('Usage: npm run desk:buy-inference [-- --pool <Hedera pool ID>]');
  } else if (!HEDERA_ENTITY_ID.test(values.pool)) {
    throw new Error('Pass one Hedera pool ID as --pool');
  } else {
    const operatorId = process.env.HEDERA_OPERATOR_ID;
    if (!HEDERA_ENTITY_ID.test(operatorId)) throw new Error('Set HEDERA_OPERATOR_ID');
    if (!HEDERA_ENTITY_ID.test(process.env.HEDERA_HCS_TOPIC_ID)) throw new Error('Set HEDERA_HCS_TOPIC_ID');
    if (!process.env.HEDERA_OPERATOR_KEY) throw new Error('Set HEDERA_OPERATOR_KEY');
    const operatorKey = PrivateKey.fromString(process.env.HEDERA_OPERATOR_KEY);

    const route = await readPoolVerdict(values.pool);
    if (!route) throw new Error(`No saved verdict for pool ${values.pool}`);

    const callRhizo = () => buyX402Resource({
      signer: createClientHederaSigner(operatorId, operatorKey, { network: 'hedera:testnet' }),
      url: process.env.RHIZO_URL ?? 'https://api.rhizo.reza.dev/v1/chat/completions',
      method: 'POST',
      body: {
        model: values.model,
        messages: buildInferencePrompt({ poolId: values.pool, verdict: route.label, reason: route.reason, asset: route.asset, budgetHbar: 1 }),
        max_tokens: 120,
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
      await new Promise((resolve) => setTimeout(resolve, 45000));
      bought = await callRhizo();
    }
    const text = bought.resource?.choices?.[0]?.message?.content ?? '';

    const client = Client.forTestnet().setOperator(operatorId, operatorKey);
    try {
      const logLedger = createLedgerLogger(client, process.env.HEDERA_HCS_TOPIC_ID);
      const record = bought.charged ? await logLedger({
        type: 'cost_out',
        details: {
          actor: 'hubx-desk',
          kind: 'inference_purchase',
          provider: 'rhizo',
          model: values.model,
          poolId: values.pool,
          amountAtomic: bought.amountAtomic,
          asset: bought.asset,
          paymentTransaction: bought.settlement.transaction,
        },
      }) : null;
      console.log(JSON.stringify({
        account: operatorId,
        poolId: values.pool,
        verdict: route.label,
        model: values.model,
        rationale: text.slice(0, 280),
        charged: bought.charged,
        amountAtomic: bought.amountAtomic,
        settlement: bought.settlement?.transaction ?? null,
        hcsSequence: record?.sequence ?? null,
        hcsMessage: record?.message ?? null,
      }, null, 2));
    } finally {
      client.close();
    }
  }
} catch (error) {
  console.error(`HubX desk inference purchase: ${error.message}`);
  process.exitCode = 1;
}
