const PROTOCOL_VERSION = '2024-11-05';

export const MCP_TOOLS = [
  {
    name: 'list_pools',
    description: 'List SaucerSwap pools scored by HubX with verdict, reason, 30/60-day net APR vs holding, and liquidity. Free summaries; the full verdict evidence is sold via x402 at GET /verdict.',
    inputSchema: { type: 'object', properties: {} },
  },
  {
    name: 'get_pool_summary',
    description: 'Get the free summary (verdict label, reason, APRs, liquidity, scoring time) for one pool by Hedera pool contract ID.',
    inputSchema: {
      type: 'object',
      properties: { poolId: { type: 'string', description: 'Hedera pool contract ID, e.g. 0.0.3951117' } },
      required: ['poolId'],
    },
  },
  {
    name: 'get_ledger_books',
    description: 'Read HubX HCS ledger books: paid calls, fee_in revenue, trader purchases, executed/rejected trades.',
    inputSchema: { type: 'object', properties: {} },
  },
  {
    name: 'get_lane_board',
    description: 'Read one HubX lane board (eth, meme, price, oracle): asset, verdict label, reason, and action for each row. Free summary; full lane files are on the paid REST endpoints.',
    inputSchema: {
      type: 'object',
      properties: {
        lane: { type: 'string', enum: ['eth', 'meme', 'price', 'oracle'], description: 'Lane to read' },
        risk: { type: 'string', enum: ['conservative', 'balanced', 'aggressive'], description: 'Risk profile filter (default balanced)' },
      },
      required: ['lane'],
    },
  },
];

function result(id, value) {
  return { jsonrpc: '2.0', id, result: value };
}

function error(id, code, message) {
  return { jsonrpc: '2.0', id: id ?? null, error: { code, message } };
}

function toolText(payload) {
  return {
    content: [{ type: 'text', text: JSON.stringify(payload) }],
    structuredContent: payload,
  };
}

/**
 * Minimal stateless MCP (JSON-RPC) handler for the HubX desk.
 * Tools expose the free summary surface; the paid full verdict stays on the
 * x402-gated REST endpoint so agent payment remains the settlement rail.
 */
export async function handleMcp(body, { readPools, readBooks, readLane }) {
  const id = body?.id ?? null;
  const method = body?.method;
  if (id === null && typeof method === 'string' && method.startsWith('notifications/')) return null;

  switch (method) {
    case 'initialize':
      return result(id, {
        protocolVersion: body?.params?.protocolVersion ?? PROTOCOL_VERSION,
        capabilities: { tools: {} },
        serverInfo: { name: 'hubx-desk', version: '0.1.0' },
        instructions: 'HubX scores SaucerSwap liquidity pools on Hedera. Use list_pools to browse free verdict summaries; buy the full verdict evidence via x402 at GET /verdict?asset=<poolId> (0.01 USDC, hedera:testnet).',
      });
    case 'tools/list':
      return result(id, { tools: MCP_TOOLS });
    case 'tools/call': {
      const name = body?.params?.name;
      const args = body?.params?.arguments ?? {};
      try {
        if (name === 'list_pools') return result(id, toolText({ pools: await readPools() }));
        if (name === 'get_pool_summary') {
          const pool = (await readPools()).find((entry) => entry.poolId === args.poolId);
          if (!pool) return result(id, { content: [{ type: 'text', text: `No HubX verdict summary for pool ${args.poolId}` }], isError: true });
          return result(id, toolText(pool));
        }
        if (name === 'get_ledger_books') return result(id, toolText(await readBooks()));
        if (name === 'get_lane_board') {
          const lane = args.lane;
          if (!['eth', 'meme', 'price', 'oracle'].includes(lane)) {
            return result(id, { content: [{ type: 'text', text: `Unknown lane ${lane}` }], isError: true });
          }
          const board = await readLane(lane, args.risk);
          if (!board) return result(id, { content: [{ type: 'text', text: `Lane ${lane} unavailable` }], isError: true });
          return result(id, toolText(board));
        }
        return result(id, { content: [{ type: 'text', text: `Unknown tool ${name}` }], isError: true });
      } catch (err) {
        return result(id, { content: [{ type: 'text', text: `HubX desk error: ${err.message}` }], isError: true });
      }
    }
    default:
      return error(id, -32601, `Method not found: ${method}`);
  }
}
