import assert from 'node:assert/strict';
import { describe, test } from 'node:test';
import { handleMcp } from '../src/desk/mcp.js';

const deps = {
  readPools: async () => [{ poolId: '0.0.3951117', pair: 'SAUCE/HBAR', verdict: 'TOP_PICK' }],
  readBooks: async () => ({ calls: 3, netUsdcAtomic: '10000' }),
};

describe('MCP handler', () => {
  test('initialize advertises tools capability', async () => {
    const out = await handleMcp({ jsonrpc: '2.0', id: 1, method: 'initialize', params: {} }, deps);
    assert.equal(out.result.serverInfo.name, 'hubx-desk');
    assert.ok(out.result.capabilities.tools);
  });

  test('tools/list exposes the three free-summary tools', async () => {
    const out = await handleMcp({ jsonrpc: '2.0', id: 2, method: 'tools/list' }, deps);
    assert.deepEqual(out.result.tools.map((tool) => tool.name), ['list_pools', 'get_pool_summary', 'get_ledger_books', 'get_lane_board']);
  });

  test('tools/call get_pool_summary returns the pool or an error', async () => {
    const hit = await handleMcp({ jsonrpc: '2.0', id: 3, method: 'tools/call', params: { name: 'get_pool_summary', arguments: { poolId: '0.0.3951117' } } }, deps);
    assert.equal(hit.result.structuredContent.poolId, '0.0.3951117');
    const miss = await handleMcp({ jsonrpc: '2.0', id: 4, method: 'tools/call', params: { name: 'get_pool_summary', arguments: { poolId: '0.0.42' } } }, deps);
    assert.equal(miss.result.isError, true);
  });

  test('notifications need no response; unknown methods error', async () => {
    assert.equal(await handleMcp({ jsonrpc: '2.0', method: 'notifications/initialized' }, deps), null);
    const out = await handleMcp({ jsonrpc: '2.0', id: 9, method: 'bogus' }, deps);
    assert.equal(out.error.code, -32601);
  });
});
