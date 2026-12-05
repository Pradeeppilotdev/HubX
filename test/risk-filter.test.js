import assert from 'node:assert/strict';
import { describe, test } from 'node:test';
import { aggregateDaily } from '../src/desk/books.js';
import { applyRisk, normalizeRisk, sizeScaleFor } from '../src/desk/risk-filter.js';

describe('risk profiles', () => {
  const rows = [
    { label: 'HOT', readings: {} },
    { label: 'HOT_STRETCHED', readings: {} },
    { label: 'HOT', readings: { thin_pool: true } },
    { label: 'UNTRUSTED', readings: {} },
    { label: 'WAIT', readings: {} },
  ];

  test('conservative keeps only strong labels, drops thin/untrusted, scales 25%', () => {
    const out = applyRisk('eth', rows, 'conservative');
    assert.deepEqual(out.rows.map((r) => r.label), ['HOT']);
    assert.equal(out.sizeScale, 0.25);
    assert.equal(sizeScaleFor('conservative'), 0.25);
  });

  test('balanced and aggressive keep everything; unknown profile normalizes', () => {
    assert.equal(applyRisk('eth', rows, 'balanced').rows.length, 5);
    assert.equal(applyRisk('eth', rows, 'aggressive').rows.length, 5);
    assert.equal(normalizeRisk('yolo'), 'balanced');
    assert.equal(normalizeRisk(undefined), 'balanced');
  });

  test('oracle conservative keeps only OK flags', () => {
    const oracleRows = [{ flag: 'OK' }, { flag: 'WARN' }, { flag: 'NONE' }];
    assert.deepEqual(applyRisk('oracle', oracleRows, 'conservative').rows.map((r) => r.flag), ['OK']);
  });
});

describe('aggregateDaily', () => {
  test('nets fee_in against cost_out per UTC day, HBAR costs separate', () => {
    const days = aggregateDaily([
      { type: 'call', ts: '2026-12-05T10:00:00Z', details: {} },
      { type: 'fee_in', ts: '2026-12-05T10:00:01Z', details: { asset: '0.0.429274', amountAtomic: '10000' } },
      { type: 'cost_out', ts: '2026-12-05T10:01:00Z', details: { asset: '0.0.429274', amountAtomic: '3000' } },
      { type: 'cost_out', ts: '2026-12-05T10:02:00Z', details: { asset: '0.0.0', amountAtomic: '1000000' } },
      { type: 'trade', ts: '2026-12-05T10:03:00Z', details: { status: 'EXECUTED' } },
    ]);
    assert.equal(days.length, 1);
    assert.equal(days[0].netUsdcAtomic, '7000');
    assert.equal(days[0].costOutTinybar, '1000000');
    assert.equal(days[0].tradesExecuted, 1);
  });
});
