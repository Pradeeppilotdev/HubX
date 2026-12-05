import { parseArgs } from 'node:util';
import { Client, PrivateKey } from '@hiero-ledger/sdk';
import { createClientHederaSigner } from '@x402/hedera';
import { buildInferencePrompt, executeTestnetSwap, parseLlmAction, readTreasuryHbar, runAgent } from './agent.js';
import { aggregateBooks } from './books.js';
import { buyVerdict } from './buy.js';
import { buyX402Resource } from './generic-buy.js';
import { HEDERA_ENTITY_ID } from './brief.js';
import { createLedgerLogger } from './ledger.js';
import { readEnsProfile } from './ens.js';
import { PAYMENT_NETWORK } from './offer.js';
import { readPoolSummaries } from './verdict.js';

const MIRROR = 'https://testnet.mirrornode.hedera.com/api/v1';
const PROFILES = {
  conservative: { minLiquidityUsd: 100000, maxLossPct: 5 },
  balanced: { minLiquidityUsd: 50000, maxLossPct: 10 },
  aggressive: { minLiquidityUsd: 0, maxLossPct: 25 },
};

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
      budget: { type: 'string', default: '1' },
      risk: { type: 'string', default: 'conservative' },
      'no-ens': { type: 'boolean', default: false },
      help: { type: 'boolean', short: 'h' },
    },
  });
  if (values.help) {
    console.log('Usage: npm run desk:demo -- [--budget <HBAR>] [--risk conservative|balanced|aggressive]');
    console.log('Client flow: pick best route under the rules, buy verdict + LLM rationale,');
    console.log('execute testnet swap; then evaluate an AVOID pool and show the guardrail block. All logged to HCS.');
  } else if (!PROFILES[values.risk]) {
    throw new Error('Pass --risk conservative, balanced, or aggressive');
  } else {
    const budget = Number(values.budget);
    if (!(budget > 0)) throw new Error('Pass a positive --budget in HBAR');
    const rules = PROFILES[values.risk];
    const buyerId = process.env.HEDERA_BUYER_ID;
    if (!HEDERA_ENTITY_ID.test(buyerId)) throw new Error('Set HEDERA_BUYER_ID to the trader testnet account');
    if (!HEDERA_ENTITY_ID.test(process.env.HEDERA_OPERATOR_ID)) throw new Error('Set HEDERA_OPERATOR_ID');
    if (!HEDERA_ENTITY_ID.test(process.env.HEDERA_HCS_TOPIC_ID)) throw new Error('Set HEDERA_HCS_TOPIC_ID');

    const ensName = process.env.HUBX_ENS_NAME ?? 'hubxdesk.eth';
    const ensProfile = values['no-ens'] ? null
      : await readEnsProfile(ensName).catch((error) => ({ name: ensName, error: error.message }));

    const summaries = await readPoolSummaries();
    const candidates = summaries
      .filter((pool) => (pool.verdict === 'TOP_PICK' || pool.verdict === 'SUPPLY')
        && (pool.liquidityUsd ?? 0) >= rules.minLiquidityUsd && pool.apr30 !== null)
      .sort((a, b) => b.apr30 - a.apr30);
    const pick = candidates[0];
    const blocked = summaries.find((pool) => pool.verdict === 'AVOID');
    if (!pick) throw new Error(`No ${values.risk} candidate qualifies under the client rules`);
    if (!blocked) throw new Error('No AVOID pool available for the guardrail demonstration');

    const buyerKey = readKey('HEDERA_BUYER_KEY');
    const signer = createClientHederaSigner(buyerId, buyerKey, { network: PAYMENT_NETWORK });
    const buyerClient = Client.forTestnet().setOperator(buyerId, buyerKey);
    const operatorClient = Client.forTestnet()
      .setOperator(process.env.HEDERA_OPERATOR_ID, readKey('HEDERA_OPERATOR_KEY'));
    const logLedger = createLedgerLogger(operatorClient, process.env.HEDERA_HCS_TOPIC_ID);
    const shared = {
      requestedHbar: budget,
      buyVerdictFn: (asset) => buyVerdict(asset, {
        signer,
        recipientId: process.env.HUBX_PAY_TO ?? process.env.HEDERA_OPERATOR_ID,
        port: Number(process.env.PORT ?? 3000),
        origin: process.env.HUBX_DESK_URL,
      }),
      getTreasuryHbar: () => readTreasuryHbar({ accountId: buyerId }),
      executeSwap: (hbarAmount) => executeTestnetSwap({ client: buyerClient, buyerId, hbarAmount }),
      logLedger,
    };
    const buyInference = async ({ poolId, verdict, reason, asset }) => {
      const model = process.env.RHIZO_MODEL ?? 'nvidia/nemotron-3.5-bolt';
      const callRhizo = () => buyX402Resource({
        signer,
        method: 'POST',
        url: process.env.RHIZO_URL ?? 'https://api.rhizo.reza.dev/v1/chat/completions',
        body: {
          model,
          messages: buildInferencePrompt({ poolId, verdict, reason, asset, budgetHbar: budget, maxLossPct: rules.maxLossPct }),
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
        ...parseLlmAction(bought.resource?.choices?.[0]?.message?.content ?? ''),
        amountAtomic: bought.amountAtomic,
        asset: bought.asset,
        settlement: bought.settlement,
      };
    };

    try {
      const pickedRun = await runAgent({ poolId: pick.poolId, ...shared, buyInference });
      const blockedRun = await runAgent({ poolId: blocked.poolId, ...shared });
      let books = null;
      try {
        books = await readBooks(process.env.HEDERA_HCS_TOPIC_ID);
      } catch (error) {
        books = { error: error.message };
      }
      console.log(JSON.stringify({
        ensProfile,
        client: { request: `put ${budget} HBAR to work, ${values.risk}`, rules },
        picked: {
          poolId: pick.poolId, pair: pick.pair, verdict: pick.verdict, apr30Pct: pick.apr30,
          decision: pickedRun.decision, swap: pickedRun.swap ? { status: pickedRun.swap.status, transactionId: pickedRun.swap.transactionId } : null,
          inference: pickedRun.inference,
          inferenceError: pickedRun.inferenceError,
        },
        guardrailDemo: {
          poolId: blocked.poolId, pair: blocked.pair, verdict: blocked.verdict, decision: blockedRun.decision,
        },
        ledgerSequences: [...pickedRun.ledgerSequences, ...blockedRun.ledgerSequences],
        books,
      }, null, 2));
    } finally {
      buyerClient.close();
      operatorClient.close();
    }
  }
} catch (error) {
  console.error(`HubX demo: ${error.message}`);
  process.exitCode = 1;
}
