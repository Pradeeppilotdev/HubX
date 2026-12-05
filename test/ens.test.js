import assert from 'node:assert/strict';
import { test } from 'node:test';
import { profileFromTexts } from '../src/desk/ens.js';

test('profileFromTexts maps ENS text records to the client profile shape', () => {
  const profile = profileFromTexts('hubxdesk.eth', '0xCE88862b91bbEfAB6AfB0D46abD5050dA5177b44', {
    url: 'https://example.com',
    'agent-endpoint[mcp]': 'https://example.com/mcp',
    'payment-preferences': '{"chains":[]}',
  });
  assert.equal(profile.name, 'hubxdesk.eth');
  assert.equal(profile.url, 'https://example.com');
  assert.equal(profile.mcp, 'https://example.com/mcp');
  assert.equal(profile.a2a, null);
  assert.equal(profile.paymentPreferences, '{"chains":[]}');
});
