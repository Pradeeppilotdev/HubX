import { randomUUID } from 'node:crypto';
import { rename, unlink, writeFile } from 'node:fs/promises';
import { parseArgs } from 'node:util';
import { readMarketBackfill } from './backfill.js';

async function publishResult(output, data) {
  const staged = `${output}.${randomUUID()}.tmp`;
  try {
    await writeFile(staged, data, { flag: 'wx' });
    await rename(staged, output);
  } catch (error) {
    if (error.code !== 'EEXIST') await unlink(staged).catch(() => {});
    throw error;
  }
}

try {
  const { values } = parseArgs({
    options: {
      network: { type: 'string' },
      tokens: { type: 'string' },
      end: { type: 'string' },
      output: { type: 'string' },
      help: { type: 'boolean', short: 'h' },
    },
  });
  if (values.help) {
    console.log('Usage: node src/market/backfill-cli.js [--network mainnet|testnet] [--tokens HTS_ID,...] [--end YYYY-MM-DD] [--output PATH]');
  } else {
    let endUnixSeconds;
    if (values.end !== undefined) {
      const end = new Date(`${values.end}T00:00:00.000Z`);
      if (!Number.isFinite(end.getTime()) || end.toISOString().slice(0, 10) !== values.end) {
        throw new Error('Use YYYY-MM-DD for the exclusive UTC end date');
      }
      endUnixSeconds = end.getTime() / 1000;
    }
    const result = await readMarketBackfill({
      network: values.network,
      tokenIds: values.tokens?.split(',').map((id) => id.trim()),
      endUnixSeconds,
      onSegment: ({ fromUnixSeconds, toUnixSecondsExclusive }) => {
        const from = new Date(fromUnixSeconds * 1000).toISOString().slice(0, 10);
        const to = new Date(toUnixSecondsExclusive * 1000).toISOString().slice(0, 10);
        console.error(`HubX backfill processed ${from} to ${to} UTC`);
      },
    });
    const data = JSON.stringify(result) + '\n';
    if (values.output === undefined) {
      process.stdout.write(data);
    } else {
      await publishResult(values.output, data);
    }
  }
} catch (error) {
  console.error(`HubX market backfill: ${error.message}`);
  process.exitCode = 1;
}
