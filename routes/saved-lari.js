const CURRENCIES = ['SAUCE', 'HBAR'];
const MILLISECONDS_PER_DAY = 86400000;

export function savedLariReward(pool, rewards, prices, now = Date.now()) {
  const amounts = rewards?.pools?.[pool.contractId];
  if (!amounts || !CURRENCIES.every(currency => Object.hasOwn(amounts, currency))) return null;

  const start = Date.parse(rewards.epochStart);
  const end = Date.parse(rewards.epochEnd);
  const asOf = Date.parse(rewards.asOf);
  if (!(start <= asOf && asOf < end && start <= now && now < end)) return null;

  const basis = {
    epoch: rewards.epochNumber,
    epochStart: rewards.epochStart,
    epochEnd: rewards.epochEnd,
    epochDays: (end - start) / MILLISECONDS_PER_DAY,
    source: 'Backfill rewards section',
  };
  if (pool.version === 'v1' && CURRENCIES.every(currency => amounts[currency] === null)) {
    return { ...basis, status: 'INPUT_ESTIMATE', aprPct: 0, epochRewardUsd: 0, allocations: [] };
  }
  if (!CURRENCIES.every(currency => Number.isFinite(amounts[currency]) && amounts[currency] >= 0)) return null;

  const allocations = CURRENCIES.map(token => {
    const amount = amounts[token];
    const price = prices[token];
    const usd = amount === 0 ? 0 : Number.isFinite(price) && price > 0 ? amount * price : null;
    return { token, amount, usd };
  });
  if (allocations.some(({ usd }) => usd === null)) {
    return { ...basis, status: 'PENDING_DATA', aprPct: null, reason: 'Missing USD price for a saved LARI allocation' };
  }
  const epochRewardUsd = allocations.reduce((total, { usd }) => total + usd, 0);
  if (epochRewardUsd > 0 && !(pool.liquidityUsd > 0)) {
    return { ...basis, status: 'PENDING_DATA', aprPct: null, reason: 'Missing liquidity for a saved LARI allocation' };
  }
  const aprPct = epochRewardUsd === 0 ? 0 : epochRewardUsd / pool.liquidityUsd * 100 * 365 / basis.epochDays;
  return { ...basis, status: 'INPUT_ESTIMATE', aprPct, allocations, epochRewardUsd };
}
