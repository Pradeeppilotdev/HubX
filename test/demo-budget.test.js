import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { loadDemoBudget, saveDemoBudget } from '../src/desk/demo-budget.js';

test('demo budget survives a restart', () => {
  const path = join(mkdtempSync(join(tmpdir(), 'hubx-demo-')), 'state.json');
  assert.deepEqual(loadDemoBudget(path), { runCount: 0, lastRunAt: 0 });
  saveDemoBudget(path, { runCount: 7, lastRunAt: 1234, lines: ['ignored'] });
  assert.deepEqual(loadDemoBudget(path), { runCount: 7, lastRunAt: 1234 });
});

test('a corrupt demo budget file falls back to zero', () => {
  const path = join(mkdtempSync(join(tmpdir(), 'hubx-demo-')), 'state.json');
  writeFileSync(path, '{not json');
  assert.deepEqual(loadDemoBudget(path), { runCount: 0, lastRunAt: 0 });
  writeFileSync(path, JSON.stringify({ runCount: -3, lastRunAt: 'x' }));
  assert.deepEqual(loadDemoBudget(path), { runCount: 0, lastRunAt: 0 });
});
