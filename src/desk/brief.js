import { readMarketSnapshot } from '../market/snapshot.js';

export const HEDERA_ENTITY_ID = /^\d+\.\d+\.\d+$/;

export async function readMarketBrief(tokenId, {
  network = 'mainnet',
  readSnapshot = readMarketSnapshot,
} = {}) {
  if (typeof tokenId !== 'string' || !HEDERA_ENTITY_ID.test(tokenId)) {
    throw new Error('Expected a Hedera token ID');
  }

  const snapshot = await readSnapshot({ network, tokenIds: [tokenId] });
  const token = snapshot.tokens.find((entry) => entry.id === tokenId);
  const pool = snapshot.pools.find((entry) => entry.contractId === token?.poolContractId);
  if (!token || !pool) throw new Error('The snapshot did not contain the requested market');

  return {
    type: 'market_brief',
    marketNetwork: snapshot.network,
    asOf: snapshot.asOf,
    token: { id: token.id, symbol: token.symbol, priceUsd: token.priceUsd },
    pool: {
      contractId: pool.contractId,
      version: pool.version,
      liquidityUsd: pool.liquidityUsd,
    },
    activity: {
      ...snapshot.eventWindow,
      observedSwaps: pool.events.filter(({ type }) => type === 'swap').length,
      eventWindowComplete: pool.eventWindowComplete,
    },
  };
}

export function makePaymentAudit(context, brief) {
  if (!context.result.success || !context.result.transaction) {
    throw new Error('A settled transaction is required for an HCS receipt');
  }
  if (!brief) throw new Error('The settled request has no market brief to record');

  return {
    version: 1,
    type: 'market_brief_purchased',
    tokenId: brief.token.id,
    marketNetwork: brief.marketNetwork,
    marketAsOf: brief.asOf,
    paymentNetwork: context.requirements.network,
    assetId: context.requirements.asset,
    amountAtomic: context.result.amount ?? context.requirements.amount,
    paymentTransaction: context.result.transaction,
  };
}
