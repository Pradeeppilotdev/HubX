import { readFileSync, renameSync, writeFileSync } from 'node:fs';

// The live demo spends real testnet HBAR from the trader wallet, so its run
// budget is kept on disk: a desk restart must not hand out a fresh budget.
export function loadDemoBudget(path) {
  try {
    const saved = JSON.parse(readFileSync(path, 'utf8'));
    const runCount = Number.isInteger(saved.runCount) && saved.runCount >= 0 ? saved.runCount : 0;
    const lastRunAt = Number.isFinite(saved.lastRunAt) && saved.lastRunAt >= 0 ? saved.lastRunAt : 0;
    return { runCount, lastRunAt };
  } catch {
    return { runCount: 0, lastRunAt: 0 };
  }
}

export function saveDemoBudget(path, { runCount, lastRunAt }) {
  const temporary = `${path}.tmp`;
  writeFileSync(temporary, `${JSON.stringify({ runCount, lastRunAt })}\n`);
  renameSync(temporary, path);
}
