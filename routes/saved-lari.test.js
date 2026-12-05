import assert from 'node:assert/strict';
import test from 'node:test';
import { savedLariReward } from './saved-lari.js';

const pool = { contractId: '0.0.3964804', version: 'v2', liquidityUsd: 1000000 };
const oldPool = { contractId: '0.0.123', version: 'v1' };
const rewards = {
  asOf: '2026-12-05T04:00:00Z',
  epochNumber: 80,
  epochStart: '2026-11-30T17:00:00Z',
  epochEnd: '2026-12-14T17:00:00Z',
  pools: {
    [pool.contractId]: { SAUCE: 181434.9742, HBAR: 19270 },
    [oldPool.contractId]: { SAUCE: null, HBAR: null },
  },
};
const now = Date.parse(rewards.asOf);

test('prices saved whole-token LARI allocations over the recorded epoch', () => {
  const result = savedLariReward(pool, rewards, { SAUCE: 0.021, HBAR: 0.07 }, now);
  const rewardUsd = 181434.9742 * 0.021 + 19270 * 0.07;
  assert.equal(result.epochRewardUsd, rewardUsd);
  assert.equal(result.epoch, 80);
  assert.equal(result.epochDays, 14);
  assert.equal(result.aprPct, rewardUsd / 1000000 * 100 * 365 / 14);
});

test('preserves zero allocations and uses fallback for an expired saved epoch', () => {
  assert.equal(savedLariReward(pool, rewards, { HBAR: 0.07 }, now).status, 'PENDING_DATA');
  assert.equal(savedLariReward(oldPool, rewards, {}, now).aprPct, 0);
  const zero = { ...rewards, pools: { [pool.contractId]: { SAUCE: 0, HBAR: 0 } } };
  assert.equal(savedLariReward(pool, zero, {}, now).aprPct, 0);
  assert.equal(savedLariReward(pool, rewards, {}, Date.parse(rewards.epochEnd)), null);
  assert.equal(savedLariReward({ ...pool, contractId: '0.0.999' }, rewards, {}, now), null);
});
