import { readFileSync, renameSync, writeFileSync } from 'node:fs';

// The live demo spends real testnet HBAR from the trader wallet, so its run
// budget is kept on disk: a desk restart must not hand out a fresh budget.
// The budget is per UTC day and resets at 00:00 UTC. The last executed trade
// and the last guardrail refusal are kept too, so a visitor who hits the
// limit can still be shown a recorded run.

export function utcDay(nowMs) {
  return new Date(nowMs).toISOString().slice(0, 10);
}

export function nextUtcMidnight(nowMs) {
  const date = new Date(nowMs);
  return new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate() + 1)).toISOString();
}

const record = (value) => (value && typeof value === 'object' && !Array.isArray(value) ? value : null);

export function loadDemoBudget(path, nowMs = Date.now()) {
  let saved = {};
  try { saved = JSON.parse(readFileSync(path, 'utf8')) ?? {}; } catch { /* fresh budget */ }
  const state = {
    day: typeof saved.day === 'string' ? saved.day : null,
    runCount: Number.isInteger(saved.runCount) && saved.runCount >= 0 ? saved.runCount : 0,
    lastRunAt: Number.isFinite(saved.lastRunAt) && saved.lastRunAt >= 0 ? saved.lastRunAt : 0,
    lastExecuted: record(saved.lastExecuted),
    lastRefusal: record(saved.lastRefusal),
  };
  rollDemoDay(state, nowMs);
  return state;
}

/** Start a new day's budget when the UTC date has changed. Returns true if it rolled. */
export function rollDemoDay(state, nowMs = Date.now()) {
  const today = utcDay(nowMs);
  if (state.day === today) return false;
  state.day = today;
  state.runCount = 0;
  return true;
}

export function saveDemoBudget(path, { day, runCount, lastRunAt, lastExecuted = null, lastRefusal = null }) {
  const temporary = `${path}.tmp`;
  writeFileSync(temporary, `${JSON.stringify({ day, runCount, lastRunAt, lastExecuted, lastRefusal })}\n`);
  renameSync(temporary, path);
}
