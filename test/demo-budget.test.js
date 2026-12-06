import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { loadDemoBudget, nextUtcMidnight, rollDemoDay, saveDemoBudget } from '../src/desk/demo-budget.js';

const NOON = Date.parse('2026-12-06T12:00:00.000Z');
const tempPath = () => join(mkdtempSync(join(tmpdir(), 'hubx-demo-')), 'state.json');

test('demo budget survives a restart within the same UTC day', () => {
  const path = tempPath();
  assert.equal(loadDemoBudget(path, NOON).runCount, 0);
  const executed = { pair: 'SAUCE/HBAR', sequences: [1, 2] };
  saveDemoBudget(path, { day: '2026-12-06', runCount: 7, lastRunAt: 1234, lastExecuted: executed, lines: ['ignored'] });
  const loaded = loadDemoBudget(path, NOON);
  assert.equal(loaded.runCount, 7);
  assert.equal(loaded.lastRunAt, 1234);
  assert.deepEqual(loaded.lastExecuted, executed);
  assert.equal(loaded.lastRefusal, null);
});

test('demo budget resets at 00:00 UTC but keeps the recorded run', () => {
  const path = tempPath();
  saveDemoBudget(path, { day: '2026-12-06', runCount: 15, lastRunAt: 1, lastRefusal: { pair: 'X' } });
  const nextDay = loadDemoBudget(path, Date.parse('2026-12-07T00:00:01.000Z'));
  assert.equal(nextDay.runCount, 0);
  assert.equal(nextDay.day, '2026-12-07');
  assert.deepEqual(nextDay.lastRefusal, { pair: 'X' });
  const state = { day: '2026-12-06', runCount: 15 };
  assert.equal(rollDemoDay(state, Date.parse('2026-12-06T23:59:59.000Z')), false);
  assert.equal(state.runCount, 15);
  assert.equal(rollDemoDay(state, Date.parse('2026-12-07T00:00:00.000Z')), true);
  assert.equal(state.runCount, 0);
  assert.equal(nextUtcMidnight(NOON), '2026-12-07T00:00:00.000Z');
});

test('a corrupt or old-format demo budget file starts a fresh day', () => {
  const path = tempPath();
  writeFileSync(path, '{not json');
  assert.equal(loadDemoBudget(path, NOON).runCount, 0);
  writeFileSync(path, JSON.stringify({ runCount: 12, lastRunAt: 5 }));
  const old = loadDemoBudget(path, NOON);
  assert.equal(old.runCount, 0);
  assert.equal(old.day, '2026-12-06');
});
