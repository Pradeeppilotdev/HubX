import { parseArgs } from 'node:util';
import { readMarketSnapshot } from './snapshot.js';

try {
  const { values } = parseArgs({
    options: {
      network: { type: 'string' },
      tokens: { type: 'string' },
      hours: { type: 'string', default: '24' },
      'max-pages': { type: 'string', default: '12' },
      help: { type: 'boolean', short: 'h' },
    },
  });
  if (values.help) {
    console.log('Usage: npm run market:snapshot -- [--network mainnet|testnet] [--tokens HTS_ID,...] [--hours 1–24] [--max-pages 1–50]');
  } else {
    const snapshot = await readMarketSnapshot({
      network: values.network,
      tokenIds: values.tokens?.split(',').map((id) => id.trim()),
      lookbackHours: Number(values.hours),
      maxPages: Number(values['max-pages']),
    });
    console.log(JSON.stringify(snapshot, null, 2));
  }
} catch (error) {
  console.error(`HubX market snapshot: ${error.message}`);
  process.exitCode = 1;
}
