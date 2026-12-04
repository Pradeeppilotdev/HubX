const BASE = 'https://mainnet.mirrornode.hedera.com/api/v1';
const knownPoolIds = ['0.0.3964804', '0.0.3951117', '0.0.3964790', '0.0.10418141'];
const stakingIds = ['0.0.1412503', '0.0.1460199', '0.0.800'];
// Bonzo's published accounts list identifies these as treasury or staking-reward accounts.
// 0.0.8489913 is the xBONZO staking contract: Mirror Node transfers show BONZO
// deposited there while xBONZO receipts are minted.
const bonzoExcluded = [
  '0.0.8302193', '0.0.8312259', '0.0.8326196',
  '0.0.8326242', '0.0.8326207', '0.0.8326258', '0.0.8489913'
];

async function get(url, preciseBalances = false) {
  for (let attempt = 0; attempt < 3; attempt++) {
    const r = await fetch(url, { signal: AbortSignal.timeout(12000), headers: { accept: 'application/json' } });
    if (r.status === 429 || r.status >= 500) { await new Promise(resolve => setTimeout(resolve, 300 * (attempt + 1))); continue; }
    if (!r.ok) throw new Error(`${r.status} ${new URL(url).pathname}`);
    const raw = await r.text();
    return JSON.parse(preciseBalances ? raw.replace(/"balance"\s*:\s*(\d+)/g, '"balance":"$1"') : raw);
  }
  throw new Error(`Mirror Node unavailable at ${new URL(url).pathname}`);
}
function pct(a, b) { return b > 0n ? Number((a * 1000000n) / b) / 10000 : null; }
function ageDays(created, at) { return Math.floor((at - Number(String(created).split('.')[0])) / 86400); }

async function excludedBalance(tokenId, account) {
  if (tokenId === 'HBAR') {
    const p = await get(`${BASE}/accounts/${account}?transactions=false`, true);
    return BigInt(p.balance?.balance ?? 0);
  }
  const p = await get(`${BASE}/tokens/${tokenId}/balances?account.id=${account}&limit=1`, true);
  return BigInt(p.balances?.find(x => x.account === account)?.balance ?? 0);
}

async function largeHolders(tokenId, supply, excluded) {
  let threshold = supply / 1000n; // At most 1000 balances can exceed 0.1% of supply.
  if (threshold < 1n) threshold = 1n;
  let candidates = [];
  for (let pass = 0; pass < 3; pass++) {
    const route = tokenId === 'HBAR' ? '/balances' : `/tokens/${tokenId}/balances`;
    let next = `${BASE}${route}?account.balance=gte:${threshold}&limit=100`;
    candidates = [];
    let pages = 0;
    while (next) {
      if (++pages > 100) throw new Error('Holder query exceeded 100 pages');
      const p = await get(next, true);
      for (const x of p.balances ?? []) if (BigInt(x.balance) >= threshold) candidates.push({ account: x.account, balance: BigInt(x.balance) });
      next = p.links?.next ? new URL(p.links.next, BASE).href : null;
    }
    if (candidates.filter(x => !excluded.has(x.account)).length >= 10 || threshold === 1n) break;
    threshold /= 10n;
    if (threshold < 1n) threshold = 1n;
  }
  const eligible = candidates.filter(x => !excluded.has(x.account)).sort((a, b) => a.balance === b.balance ? 0 : a.balance > b.balance ? -1 : 1);
  if (eligible.length < 10) throw new Error('Fewer than ten non-excluded holders found');
  return { top: eligible.slice(0, 10), threshold, candidateCount: candidates.length };
}

async function concentration(tokenId, supply, excluded) {
  const [holders, excludedValues] = await Promise.all([
    largeHolders(tokenId, supply, excluded),
    Promise.all([...excluded].map(async account => ({ account, balance: await excludedBalance(tokenId, account) })))
  ]);
  const excludedTotal = excludedValues.reduce((sum, x) => sum + x.balance, 0n);
  const denominator = supply - excludedTotal;
  if (denominator <= 0n) throw new Error('Excluded balances exceed supply');
  const topTotal = holders.top.reduce((sum, x) => sum + x.balance, 0n);
  return { status: 'LIVE', top10SharePct: pct(topTotal, denominator), top10: holders.top.map(x => ({ account: x.account, rawBalance: x.balance.toString() })), eligibleSupplyRaw: denominator.toString(), excluded: excludedValues.filter(x => x.balance > 0n).map(x => ({ account: x.account, rawBalance: x.balance.toString() })), scannedAboveThreshold: holders.candidateCount, thresholdRaw: holders.threshold.toString(), source: `${BASE}/${tokenId === 'HBAR' ? 'balances' : `tokens/${tokenId}/balances`}` };
}

export async function tokenRisks(data, at = Date.now() / 1000) {
  const pools = new Set([...knownPoolIds, ...data.pools.map(p => p.contractId)]);
  const symbols = new Map();
  for (const p of data.pools) for (const t of [p.tokenA, p.tokenB]) symbols.set(t.symbol, t);
  const results = {};
  for (const symbol of new Set(['HBAR', 'SAUCE', 'DOVU', 'gib', 'BONZO', 'HBARX', ...symbols.keys()])) {
    const token = symbols.get(symbol);
    if (!token) continue;
    try {
      const info = await get(`${BASE}/tokens/${token.id}`);
      const supply = BigInt(info?.total_supply ?? 0);
      if (supply <= 0n) throw new Error('Supply unavailable');
      const keys = { admin: !!info.admin_key, wipe: !!info.wipe_key, freeze: !!info.freeze_key, pause: !!info.pause_key, supply: !!info.supply_key };
      const unlimitedMint = keys.supply && info.supply_type === 'INFINITE';
      const excluded = new Set([...pools, ...stakingIds, info.treasury_account_id, ...(symbol === 'BONZO' ? bonzoExcluded : [])]);
      const holders = await concentration(token.id, supply, excluded);
      const created = info.created_timestamp;
      const age = created ? ageDays(created, at) : null;
      const reasons = [];
      if (keys.wipe) reasons.push('wipe key exists');
      if (keys.freeze) reasons.push('freeze key exists');
      if (keys.pause) reasons.push('pause key exists');
      if (unlimitedMint) reasons.push('supply key permits unlimited minting');
      if (holders.top10SharePct > 50) reasons.push(`top ten non-excluded holders own ${holders.top10SharePct}%`);
      const status = reasons.length ? 'UNTRUSTED' : age === null ? 'UNRESOLVED' : 'TRUSTED';
      results[symbol] = { status, trusted: status === 'TRUSTED' ? true : status === 'UNTRUSTED' ? false : null, reason: status === 'TRUSTED' ? 'No flagged keys or holder concentration above 50%' : reasons.join('; ') || 'Token age unavailable',
        tokenId: token.id, tokenName: info.name, tokenSymbol: info.symbol, keys, supplyType: info.supply_type, maxSupplyRaw: info.max_supply,
        unlimitedMint, ageDays: age, createdTimestamp: created ?? null, holders,
        source: `${BASE}/tokens/${token.id}` };
    } catch (e) {
      results[symbol] = { status: 'UNRESOLVED', trusted: null, reason: e.message, tokenId: token.id };
    }
  }
  return results;
}

export async function poolLiquidities(data) {
  const result = {};
  await Promise.all(data.pools.map(async pool => {
    try {
      const assets = await Promise.all([pool.tokenA, pool.tokenB].map(async token => {
        const p = await get(`${BASE}/tokens/${token.id}/balances?account.id=${pool.contractId}&limit=1`, true);
        const raw = BigInt(p.balances?.find(x => x.account === pool.contractId)?.balance ?? 0);
        const usd = Number(raw) / 10 ** token.decimals * token.priceUsd;
        if (!Number.isFinite(usd)) throw new Error(`Unable to value ${token.symbol} balance`);
        return { symbol: token.symbol, tokenId: token.id, rawBalance: raw.toString(), priceUsd: token.priceUsd, valueUsd: Number(usd.toFixed(6)) };
      }));
      result[pool.contractId] = { status: 'LIVE_BALANCES_SNAPSHOT_PRICES', liquidityUsd: Number(assets.reduce((sum, x) => sum + x.valueUsd, 0).toFixed(6)), assets,
        source: `${BASE}/tokens/{tokenId}/balances?account.id=${pool.contractId}`, note: 'Current Mirror Node token balances valued at backfill snapshot prices' };
    } catch (e) { result[pool.contractId] = { status: 'UNRESOLVED', reason: e.message }; }
  }));
  return result;
}

export async function nativeStakingRate() {
  try {
    const [network, nodes] = await Promise.all([get(`${BASE}/network/stake`), get(`${BASE}/network/nodes?limit=100`)]);
    const eligible = (nodes.nodes ?? []).filter(n => !n.decline_reward && n.reward_rate_start > 0 && n.stake >= n.min_stake);
    if (!eligible.length) throw new Error('No eligible node reward rate');
    const rate = Math.max(...eligible.map(n => n.reward_rate_start));
    if (rate > network.max_staking_reward_rate_per_hbar) throw new Error('Node rate exceeds network maximum');
    return { status: 'LIVE', aprPct: Number((rate / 1e8 * 365 * 100).toFixed(6)), dailyTinybarPerHbar: rate, eligibleNodes: eligible.length, note: 'Best observed eligible-node daily rate, annualized; selected node and future rate may differ', source: `${BASE}/network/nodes` };
  } catch (e) { return { status: 'UNVERIFIED', aprPct: 3.2, reason: `Live native rate unavailable: ${e.message}`, source: 'Spec fallback' }; }
}
