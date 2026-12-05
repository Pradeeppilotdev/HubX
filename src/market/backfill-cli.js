import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { readMarketBackfill } from './backfill.js';
import { extendMarketBackfill } from './backfill-extension.js';
import { createBackfillCheckpoints, writeBackfillFile } from './backfill-checkpoints.js';

try {
  const { values } = parseArgs({
    options: {
      network: { type: 'string' },
      tokens: { type: 'string' },
      end: { type: 'string' },
      extend: { type: 'string' },
      output: { type: 'string' },
      help: { type: 'boolean', short: 'h' },
    },
  });
  if (values.help) {
    console.log('Usage: node src/market/backfill-cli.js [--network mainnet|testnet] [--tokens HTS_ID,...] [--end YYYY-MM-DD] [--output PATH]');
    console.log('       node src/market/backfill-cli.js --extend market-backfill.json [--output market-backfill-v2.json]');
  } else {
    let endUnixSeconds;
    if (values.end !== undefined) {
      const end = new Date(`${values.end}T00:00:00.000Z`);
      if (!Number.isFinite(end.getTime()) || end.toISOString().slice(0, 10) !== values.end) {
        throw new Error('Use YYYY-MM-DD for the exclusive UTC end date');
      }
      endUnixSeconds = end.getTime() / 1000;
    }
    const onSegment = ({ fromUnixSeconds, toUnixSecondsExclusive }) => {
      const from = new Date(fromUnixSeconds * 1000).toISOString().slice(0, 10);
      const to = new Date(toUnixSecondsExclusive * 1000).toISOString().slice(0, 10);
      console.error(`HubX backfill processed ${from} to ${to} UTC`);
    };
    let output = values.output;
    let result;
    if (values.extend !== undefined) {
      if (values.network || values.tokens || values.end) throw new Error('--extend takes its network and dates from the input');
      output ??= 'market-backfill-v2.json';
      if (resolve(output) === resolve(values.extend)) throw new Error('Choose a different output path for the extension');
      result = await extendMarketBackfill(JSON.parse(await readFile(values.extend, 'utf8')), {
        checkpoint: createBackfillCheckpoints('.hubx-backfill-cache'),
        onSegment,
        onPoolDay: ({ contractId, fromUnixSeconds, eventCount, eventPages, cached }) => {
          const day = new Date(fromUnixSeconds * 1000).toISOString().slice(0, 10);
          console.error(`Pool ${contractId} ${day} UTC: ${eventCount} events, ${eventPages} pages${cached ? ' (resumed)' : ''}`);
        },
        onPools: ({ hbarUsdc, hbarSauce }) => {
          console.error(`HBAR/SAUCE V2 pool ${hbarSauce}; HBAR/USDC V2 pool ${hbarUsdc}`);
        },
      });
    } else {
      result = await readMarketBackfill({
        network: values.network,
        tokenIds: values.tokens?.split(',').map((id) => id.trim()),
        endUnixSeconds,
        onSegment,
      });
    }
    const data = JSON.stringify(result) + '\n';
    if (output === undefined) {
      process.stdout.write(data);
    } else {
      await writeBackfillFile(output, data);
    }
  }
} catch (error) {
  console.error(`HubX market backfill: ${error.message}`);
  process.exitCode = 1;
}
