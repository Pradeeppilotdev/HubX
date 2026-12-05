import { createHash, randomUUID } from 'node:crypto';
import { mkdir, readFile, rename, unlink, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

export async function writeBackfillFile(output, data) {
  const staged = `${output}.${randomUUID()}.tmp`;
  try {
    await writeFile(staged, data, { flag: 'wx' });
    await rename(staged, output);
  } catch (error) {
    if (error.code !== 'EEXIST') await unlink(staged).catch(() => {});
    throw error;
  }
}

export function createBackfillCheckpoints(directory) {
  return async function checkpoint({ network, pool, from, to }, readSlice) {
    const key = JSON.stringify([
      1, network, pool.contractId, pool.version, pool.tokenA.id, pool.tokenB.id, from, to,
    ]);
    const name = createHash('sha256').update(key).digest('hex');
    const file = join(directory, `${name}.json`);
    try {
      const saved = JSON.parse(await readFile(file, 'utf8'));
      if (saved.key === key && Array.isArray(saved.events)
        && Number.isSafeInteger(saved.eventPages) && saved.eventPages > 0) {
        return { events: saved.events, eventPages: saved.eventPages, cached: true };
      }
    } catch (error) {
      if (error.code !== 'ENOENT' && !(error instanceof SyntaxError)) throw error;
    }

    const slice = await readSlice();
    await mkdir(directory, { recursive: true });
    await writeBackfillFile(file, JSON.stringify({ key, ...slice }) + '\n');
    return { ...slice, cached: false };
  };
}
