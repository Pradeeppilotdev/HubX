import assert from 'node:assert/strict';
import { describe, test } from 'node:test';
import { agentIdFromLogs, buildRegistrationFile, REGISTERED_TOPIC, toDataUri } from '../src/desk/erc8004.js';

const EVM = '0x0000000000000000000000000000000000b5a123';

describe('ERC-8004 registration file', () => {
  test('initial file names the agent wallet and advertises endpoints', () => {
    const file = buildRegistrationFile({ evmAddress: EVM, baseUrl: 'https://hubx.example/', ledgerTopicId: '0.0.601' });
    assert.equal(file.type, 'https://eips.ethereum.org/EIPS/eip-8004#registration-v1');
    assert.ok(file.services.some((s) => s.name === 'agentWallet' && s.endpoint === `eip155:296:${EVM}`));
    assert.ok(file.services.some((s) => s.name === 'MCP' && s.endpoint === 'https://hubx.example/mcp'));
    assert.equal(file.registrations, undefined);
    const uri = toDataUri(file);
    assert.ok(uri.startsWith('data:application/json;base64,'));
    assert.ok(Buffer.byteLength(uri) < 8192);
  });

  test('file with agentId names its own registration', () => {
    const file = buildRegistrationFile({ evmAddress: EVM, baseUrl: 'https://hubx.example', agentId: '7', ensName: 'hubxdesk.eth' });
    assert.deepEqual(file.registrations, [{ agentId: 7, agentRegistry: `eip155:296:0x8004A818BFB912233c491871b3d84c89A494BD9e` }]);
    assert.ok(file.services.some((s) => s.name === 'ENS' && s.endpoint === 'hubxdesk.eth'));
  });
});

describe('agentIdFromLogs', () => {
  test('reads agentId from the Registered topic owned by the agent', () => {
    const ownerTopic = `0x${EVM.slice(2).padStart(64, '0')}`;
    const id = agentIdFromLogs([{
      topics: [REGISTERED_TOPIC, `0x${(42n).toString(16).padStart(64, '0')}`, ownerTopic],
    }], EVM);
    assert.equal(id, '42');
    assert.throws(() => agentIdFromLogs([], EVM));
  });
});
