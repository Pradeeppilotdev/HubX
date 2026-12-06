import assert from 'node:assert/strict';
import { describe, test } from 'node:test';
import { aggregateBooks } from '../src/desk/books.js';
import { decide, encodeExactInputSingle, idToEvm, parseLlmAction, priceUsdPerHbarFromSqrt, runAgent } from '../src/desk/agent.js';

const NOW = Date.parse('2026-12-05T12:00:00.000Z');
const FRESH = new Date(NOW - 3600_000).toISOString();

describe('decide guardrails', () => {
  test('SUPPLY verdict within caps trades at the requested size', () => {
    const result = decide({ verdictLabel: 'SUPPLY', verdictAsOf: FRESH, nowMs: NOW, treasuryHbar: 10, requestedHbar: 0.5 });
    assert.equal(result.action, 'trade');
    assert.equal(result.amountHbar, 0.5);
  });

  test('TOP_PICK trades; AVOID and WAIT are refused without execution', () => {
    assert.equal(decide({ verdictLabel: 'TOP_PICK', verdictAsOf: FRESH, nowMs: NOW, treasuryHbar: 10, requestedHbar: 1 }).action, 'trade');
    assert.equal(decide({ verdictLabel: 'AVOID', verdictAsOf: FRESH, nowMs: NOW, treasuryHbar: 10, requestedHbar: 1 }).reason, 'verdict_avoid');
    assert.equal(decide({ verdictLabel: 'WAIT', verdictAsOf: FRESH, nowMs: NOW, treasuryHbar: 10, requestedHbar: 1 }).reason, 'verdict_wait');
  });

  test('oversize proposals are rejected against the treasury cap', () => {
    const result = decide({ verdictLabel: 'SUPPLY', verdictAsOf: FRESH, nowMs: NOW, treasuryHbar: 10, requestedHbar: 5 });
    assert.equal(result.action, 'reject');
    assert.equal(result.reason, 'size_exceeds_guardrail');
    assert.equal(result.capHbar, 1); // 10% of 10 HBAR beats the 2 HBAR hard cap
  });

  test('oracle divergence BLOCK refuses even a TOP_PICK', () => {
    const result = decide({ verdictLabel: 'TOP_PICK', verdictAsOf: FRESH, nowMs: NOW, treasuryHbar: 10, requestedHbar: 0.5, oracleStatus: 'BLOCK' });
    assert.equal(result.action, 'reject');
    assert.equal(result.reason, 'oracle_divergence_block');
  });

  test('stale verdicts and empty treasuries never trade', () => {
    const stale = new Date(NOW - 8 * 24 * 3600_000).toISOString();
    assert.equal(decide({ verdictLabel: 'SUPPLY', verdictAsOf: stale, nowMs: NOW, treasuryHbar: 10, requestedHbar: 1 }).reason, 'stale_verdict');
    assert.equal(decide({ verdictLabel: 'SUPPLY', verdictAsOf: FRESH, nowMs: NOW, treasuryHbar: 0, requestedHbar: 1 }).reason, 'empty_treasury');
  });
});

describe('parseLlmAction', () => {
  test('extracts a bounded proposal from model text', () => {
    const parsed = parseLlmAction('Here is my take: {"action":"supply","amountHbar":0.25,"reason":"fees beat IL"} done');
    assert.equal(parsed.llmAction, 'supply');
    assert.equal(parsed.llmAmountHbar, 0.25);
    assert.equal(parseLlmAction('no json here').llmAction, null);
    assert.equal(parseLlmAction('{"action":"yolo","amountHbar":-1}').llmAction, null);
  });
});

describe('exactInputSingle encoding', () => {
  test('encodes selector plus eight static words', () => {
    const data = encodeExactInputSingle({
      tokenInEvm: idToEvm('0.0.15058'),
      tokenOutEvm: idToEvm('0.0.5449'),
      fee: 3000,
      recipientEvm: idToEvm('0.0.9185802'),
      deadline: 1796448000,
      amountIn: 50000000n,
      amountOutMinimum: 4900000n,
    });
    assert.equal(data.length, 4 + 8 * 32);
    assert.equal(data.subarray(0, 4).toString('hex'), '414bf389');
    const words = data.toString('hex').slice(8).match(/.{64}/g);
    assert.ok(words[0].endsWith('3ad2')); // WHBAR 0.0.15058
    assert.ok(words[1].endsWith('1549')); // pool USDC 0.0.5449
    assert.ok(words[5].endsWith((50000000n).toString(16))); // amountIn
    assert.ok(words[7].endsWith('0')); // sqrtPriceLimitX96
  });
});

describe('slot0 price', () => {
  test('derives a sane USD/HBAR price from sqrtPriceX96', () => {
    // sqrt(1) * 2^96 corresponds to a raw price of 1.
    const price = priceUsdPerHbarFromSqrt(2n ** 96n);
    assert.equal(price, 100);
  });
});

describe('aggregateBooks', () => {
  test('nets USDC fee_in against USDC cost_out and counts trades', () => {
    const books = aggregateBooks([
      { type: 'call', details: {} },
      { type: 'fee_in', details: { asset: '0.0.429274', amountAtomic: '10000' } },
      { type: 'fee_in', details: { asset: '0.0.429274', amountAtomic: '10000' } },
      { type: 'cost_out', details: { asset: '0.0.429274', amountAtomic: '10000' } },
      { type: 'cost_out', details: { asset: '0.0.123', amountAtomic: '999999' } },
      { type: 'trade', details: { status: 'EXECUTED' } },
      { type: 'trade', details: { status: 'REJECTED' } },
    ]);
    assert.equal(books.calls, 1);
    assert.equal(books.feeInUsdcAtomic, '20000');
    assert.equal(books.netUsdcAtomic, '10000');
    assert.equal(books.tradesExecuted, 1);
    assert.equal(books.tradesRejected, 1);
  });
});

describe('runAgent loop', () => {
  const purchase = {
    verdict: { type: 'verdict', verdict: 'TOP_PICK', route: { id: 'lp-0.0.3951117', label: 'TOP_PICK', ts: FRESH } },
    settlement: { transaction: '0.0.9185802-1796447868-940891246', amount: '10000' },
  };

  test('live loop buys, books cost_out (desk books fee_in), executes, and logs the trade', async () => {
    const logged = [];
    const result = await runAgent({
      poolId: '0.0.3951117',
      requestedHbar: 0.5,
      nowMs: NOW,
      buyVerdictFn: async () => purchase,
      getTreasuryHbar: async () => 5,
      executeSwap: async () => ({ amountOutUsdcRaw: '640000', priceUsdPerHbar: 0.128, transactionId: '0.0.501-1-2' }),
      logLedger: async (event) => { logged.push(event); return { sequence: String(logged.length) }; },
    });
    assert.equal(result.verdict, 'TOP_PICK');
    assert.equal(result.decision.action, 'trade');
    assert.deepEqual(logged.map((e) => e.type), ['cost_out', 'trade']);
    assert.equal(logged[1].details.status, 'EXECUTED');
  });

  test('paid inference is booked as cost_out and never blocks the trade decision', async () => {
    const logged = [];
    const result = await runAgent({
      poolId: '0.0.3951117',
      requestedHbar: 0.5,
      nowMs: NOW,
      buyVerdictFn: async () => purchase,
      buyInference: async () => ({
        model: 'nvidia/nemotron-3.5-bolt',
        text: 'Fees beat IL at this range.',
        llmAction: 'supply',
        llmAmountHbar: 0.5,
        amountAtomic: '3000',
        asset: '0.0.429274',
        settlement: { transaction: '0.0.7162784@1796400000.000000001', amount: '3000' },
      }),
      getTreasuryHbar: async () => 5,
      executeSwap: async () => ({ amountOutUsdcRaw: '640000', priceUsdPerHbar: 0.128, transactionId: '0.0.501-1-2' }),
      logLedger: async (event) => { logged.push(event); return { sequence: String(logged.length) }; },
    });
    assert.equal(result.inference.text, 'Fees beat IL at this range.');
    assert.equal(result.decision.action, 'trade');
    assert.deepEqual(logged.map((e) => e.type), ['cost_out', 'cost_out', 'trade']);
    assert.equal(logged[1].details.kind, 'inference_purchase');
  });

  test('LLM refuse tightens a SUPPLY decision; LLM amount clamps size', async () => {
    const logged = [];
    let executed = false;
    const base = {
      poolId: '0.0.3951117',
      requestedHbar: 0.5,
      nowMs: NOW,
      buyVerdictFn: async () => purchase,
      getTreasuryHbar: async () => 5,
      executeSwap: async () => { executed = true; return { amountOutUsdcRaw: '1', priceUsdPerHbar: 1, transactionId: '0.0.501-1-2' }; },
      logLedger: async (event) => { logged.push(event); return { sequence: String(logged.length) }; },
    };
    const refused = await runAgent({
      ...base,
      buyInference: async () => ({ model: 'm', text: '{}', llmAction: 'refuse', llmAmountHbar: null, amountAtomic: '3000', asset: '0.0.429274', settlement: { transaction: '0.0.7162784@1.1', amount: '3000' } }),
    });
    assert.equal(refused.decision.reason, 'llm_refused');
    assert.equal(executed, false);

    const clamped = await runAgent({
      ...base,
      buyInference: async () => ({ model: 'm', text: '{}', llmAction: 'supply', llmAmountHbar: 0.2, amountAtomic: '3000', asset: '0.0.429274', settlement: { transaction: '0.0.7162784@1.1', amount: '3000' } }),
    });
    assert.equal(clamped.decision.action, 'trade');
    assert.equal(clamped.decision.amountHbar, 0.2);
  });

  test('AVOID verdict buys data but the guardrail refuses execution', async () => {
    const logged = [];
    let executed = false;
    const result = await runAgent({
      poolId: '0.0.8315114',
      requestedHbar: 0.5,
      nowMs: NOW,
      buyVerdictFn: async () => ({
        ...purchase,
        verdict: { ...purchase.verdict, verdict: 'AVOID', route: { id: 'lp-0.0.8315114', label: 'AVOID', ts: FRESH } },
      }),
      getTreasuryHbar: async () => 5,
      executeSwap: async () => { executed = true; },
      logLedger: async (event) => { logged.push(event); return { sequence: String(logged.length) }; },
    });
    assert.equal(executed, false);
    assert.equal(result.decision.reason, 'verdict_avoid');
    assert.equal(logged[1].details.status, 'REJECTED');
  });
});

test('isTokenAssociated reads the Mirror Node and treats errors as not associated', async () => {
  const { isTokenAssociated } = await import('../src/desk/agent.js');
  const reply = (body, ok = true) => async () => ({ ok, json: async () => body });
  assert.equal(await isTokenAssociated('m', '0.0.1', '0.0.5', reply({ tokens: [{ token_id: '0.0.5' }] })), true);
  assert.equal(await isTokenAssociated('m', '0.0.1', '0.0.5', reply({ tokens: [] })), false);
  assert.equal(await isTokenAssociated('m', '0.0.1', '0.0.5', reply({}, false)), false);
  assert.equal(await isTokenAssociated('m', '0.0.1', '0.0.5', async () => { throw new Error('down'); }), false);
});
