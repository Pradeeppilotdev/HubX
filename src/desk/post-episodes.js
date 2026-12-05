import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { parseArgs } from 'node:util';
import { Client, PrivateKey } from '@hiero-ledger/sdk';
import { HEDERA_ENTITY_ID } from './brief.js';
import { createLedgerLogger } from './ledger.js';

/**
 * Posts new price-lane episodes (price-lane/out/episodes.jsonl) to the desk
 * HCS topic as `trade` records — the public track record judges can replay.
 * Offset state lives next to the episodes file; each row posts at most once.
 * Run on the host that generates the file (AWS collector box) with the
 * operator key in .env. --dry-run prints rows without posting or saving state.
 */
try {
  const { values } = parseArgs({
    options: {
      file: { type: 'string', default: 'price-lane/out/episodes.jsonl' },
      'dry-run': { type: 'boolean', default: false },
      limit: { type: 'string', default: '50' },
      help: { type: 'boolean', short: 'h' },
    },
  });
  if (values.help) {
    console.log('Usage: node src/desk/post-episodes.js [--file <path>] [--dry-run] [--limit <n>]');
  } else {
    const limit = Number(values.limit);
    const statePath = `${values.file}.posted-state.json`;
    let offset = 0;
    try {
      offset = JSON.parse(await readFile(statePath, 'utf8')).offset ?? 0;
    } catch { /* first run */ }
    const raw = await readFile(values.file, 'utf8');
    const lines = raw.split('\n').filter(Boolean);
    const fresh = lines.slice(offset, offset + limit);
    console.log(`episodes: ${lines.length} total, ${offset} posted, ${fresh.length} new this run`);

    let logLedger = null;
    let client = null;
    if (!values['dry-run'] && fresh.length) {
      if (!HEDERA_ENTITY_ID.test(process.env.HEDERA_OPERATOR_ID)) throw new Error('Set HEDERA_OPERATOR_ID');
      if (!HEDERA_ENTITY_ID.test(process.env.HEDERA_HCS_TOPIC_ID)) throw new Error('Set HEDERA_HCS_TOPIC_ID');
      if (!process.env.HEDERA_OPERATOR_KEY) throw new Error('Set HEDERA_OPERATOR_KEY');
      client = Client.forTestnet().setOperator(process.env.HEDERA_OPERATOR_ID, PrivateKey.fromString(process.env.HEDERA_OPERATOR_KEY));
      logLedger = createLedgerLogger(client, process.env.HEDERA_HCS_TOPIC_ID);
    }

    let posted = 0;
    try {
      for (const line of fresh) {
        let episode;
        try {
          episode = JSON.parse(line);
        } catch {
          console.error(`skipping unparseable episode line: ${line.slice(0, 120)}`);
          continue;
        }
        const details = {
          actor: 'hubx-price-lane',
          kind: 'price_episode',
          status: 'RECORDED',
          id: episode.id ?? episode.episode_id ?? null,
          asset: episode.coin ?? episode.asset ?? episode.symbol ?? null,
          label: episode.label ?? episode.verdict ?? null,
          score: episode.score ?? episode.pnl_pct ?? null,
          hash: createHash('sha256').update(line).digest('hex').slice(0, 16),
        };
        if (values['dry-run']) {
          console.log('dry-run:', JSON.stringify(details));
        } else {
          const record = await logLedger({ type: 'trade', details });
          console.log(`posted seq ${record.sequence}: ${details.asset ?? '?'} ${details.label ?? '?'}`);
        }
        posted++;
      }
    } finally {
      client?.close();
    }

    if (!values['dry-run'] && posted) {
      await writeFile(statePath, `${JSON.stringify({ offset: offset + posted })}\n`);
      console.log(`state saved: offset ${offset + posted}`);
    }
  }
} catch (error) {
  console.error(`HubX episodes poster: ${error.message}`);
  process.exitCode = 1;
}
