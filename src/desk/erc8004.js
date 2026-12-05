export const REGISTRY_EVM = '0x8004A818BFB912233c491871b3d84c89A494BD9e';
export const REGISTRY_ID = '0.0.7919997';
export const REGISTRY_CHAIN_ID = 296;
export const REGISTRATION_TYPE = 'https://eips.ethereum.org/EIPS/eip-8004#registration-v1';
export const REGISTERED_TOPIC = '0xca52e62c367d81bb2e328eb795f7c7ba24afb478408a26c0e201d155c449bc4a';
const MAX_URI_BYTES = 8192;

/**
 * Build the ERC-8004 registration file for the HubX trader agent.
 * Without `agentId` the file has no registrations[] entry (required shape
 * for the initial register() call); with it, the file names its own entry.
 */
export function buildRegistrationFile({ evmAddress, baseUrl, ensName = null, agentId = null, ledgerTopicId = null }) {
  const base = String(baseUrl).replace(/\/$/, '');
  const services = [
    { name: 'agentWallet', endpoint: `eip155:${REGISTRY_CHAIN_ID}:${evmAddress}` },
    { name: 'web', endpoint: base },
    { name: 'A2A', endpoint: `${base}/.well-known/agent.json` },
    { name: 'MCP', endpoint: `${base}/mcp` },
    { name: 'REST', endpoint: `${base}/verdict` },
  ];
  if (ensName) services.push({ name: 'ENS', endpoint: ensName });
  if (ledgerTopicId) services.push({ name: 'HCS', endpoint: `hedera:testnet:${ledgerTopicId}` });

  const file = {
    type: REGISTRATION_TYPE,
    name: 'HubX Trader Agent',
    description: 'Pays x402 for HubX SaucerSwap pool verdicts, trades only on TOP_PICK/SUPPLY under deterministic guardrails, logs every step to HCS. Desk: 0.01 USDC per verdict on hedera:testnet.',
    services,
    active: true,
  };
  if (agentId !== null && agentId !== undefined) {
    file.registrations = [{
      agentId: Number(agentId),
      agentRegistry: `eip155:${REGISTRY_CHAIN_ID}:${REGISTRY_EVM}`,
    }];
  }
  return file;
}

export function toDataUri(file) {
  const uri = `data:application/json;base64,${Buffer.from(JSON.stringify(file)).toString('base64')}`;
  if (Buffer.byteLength(uri) > MAX_URI_BYTES) throw new Error(`agentURI exceeds ${MAX_URI_BYTES} bytes`);
  return uri;
}

/** Extract agentId from Registered event logs (topic1), owned by `evmAddress`. */
export function agentIdFromLogs(logs, evmAddress) {
  const ownerTopic = `0x${evmAddress.toLowerCase().replace(/^0x/, '').padStart(64, '0')}`;
  const log = (logs ?? []).find((entry) => entry.topics?.[0]?.toLowerCase() === REGISTERED_TOPIC
    && entry.topics?.[2]?.toLowerCase() === ownerTopic);
  if (!log) throw new Error('No Registered event for this agent in the receipt logs');
  return BigInt(log.topics[1]).toString();
}
