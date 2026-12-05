import { createPublicClient, http } from 'viem';
import { sepolia } from 'viem/chains';
import { getEnsAddress, getEnsText } from 'viem/ens';

export const UNIVERSAL_RESOLVER = '0xeEeEEEeE14D718C2B47D9923Deab1335E144EeEe';
const TEXT_KEYS = ['url', 'agent-endpoint[web]', 'agent-endpoint[mcp]', 'agent-endpoint[a2a]', 'payment-preferences', 'agent-context'];

export function profileFromTexts(name, address, texts) {
  return {
    name,
    address: address ?? null,
    url: texts.url ?? null,
    web: texts['agent-endpoint[web]'] ?? null,
    mcp: texts['agent-endpoint[mcp]'] ?? null,
    a2a: texts['agent-endpoint[a2a]'] ?? null,
    paymentPreferences: texts['payment-preferences'] ?? null,
    agentContext: texts['agent-context'] ?? null,
  };
}

/**
 * Resolve a HubX ENS name (Sepolia, ENSv2 via Universal Resolver) to the
 * live endpoint + payment records a client needs before paying — the
 * name-first entry point for judges and agents.
 */
export async function readEnsProfile(name = 'hubxdesk.eth', { rpcUrl = process.env.ETH_SEPOLIA_RPC ?? 'https://ethereum-sepolia-rpc.publicnode.com', client = null } = {}) {
  const publicClient = client ?? createPublicClient({ chain: sepolia, transport: http(rpcUrl) });
  const address = await getEnsAddress(publicClient, { name, universalResolverAddress: UNIVERSAL_RESOLVER });
  const entries = await Promise.all(TEXT_KEYS.map(async (key) => [
    key,
    await getEnsText(publicClient, { name, key, universalResolverAddress: UNIVERSAL_RESOLVER }).catch(() => null),
  ]));
  return profileFromTexts(name, address, Object.fromEntries(entries));
}
