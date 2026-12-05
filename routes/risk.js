import { createHash } from 'node:crypto';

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
const protocolMintContracts = new Map([
  ['0.0.1456986', { contractId: '0.0.1456985', protocol: 'WHBAR wrapper' }],
  ['0.0.834116', { contractId: '0.0.1412503', protocol: 'Stader liquid staking' }]
]);
const stablecoinIssuers = new Map([
  ['0.0.456858', { symbol: 'USDC', issuer: 'Circle', source: 'https://www.circle.com/multi-chain-usdc/hedera' }],
  ['0.0.10282787', { symbol: 'USDT0', issuer: 'USDT0 Network', source: 'https://docs.usdt0.to/technical-documentation/deployments' }]
]);

function readVarint(bytes, start) {
  let value = 0n, shift = 0n, offset = start;
  while (offset < bytes.length && shift <= 63n) {
    const byte = bytes[offset++];
    value |= BigInt(byte & 0x7f) << shift;
    if (!(byte & 0x80)) return { value, offset };
    shift += 7n;
  }
  throw new Error('Malformed protobuf varint in supply key');
}
function supplyKeyHolder(key) {
  if (!key) return { type: 'NONE' };
  if (key._type !== 'ProtobufEncoded' || !/^(?:[0-9a-f]{2})+$/i.test(key.key)) return { type: 'UNRESOLVED', reason: 'Supply key encoding is unavailable' };
  const bytes = Buffer.from(key.key, 'hex');
  if (bytes[0] === 0x2a) {
    const outer = readVarint(bytes, 1);
    const inner = bytes.subarray(outer.offset);
    const threshold = inner[0] === 0x08 ? readVarint(inner, 1).value : null;
    return { type: 'THRESHOLD_KEY', requiredSignatures: threshold === null ? null : Number(threshold), protobufHex: key.key, sha256: createHash('sha256').update(bytes).digest('hex'), note: 'Public threshold key does not identify signer account IDs' };
  }
  if (bytes[0] !== 0x0a && bytes[0] !== 0x42) return { type: 'ACCOUNT_OR_MULTISIG', protobufHex: key.key, sha256: createHash('sha256').update(bytes).digest('hex'), reason: 'Key is not a contract ID' };
  const outer = readVarint(bytes, 1);
  if (outer.offset + Number(outer.value) !== bytes.length) return { type: 'UNRESOLVED', reason: 'Unexpected contract-key length' };
  const inner = bytes.subarray(outer.offset);
  if (inner[0] !== 0x18) return { type: 'UNRESOLVED', reason: 'Contract key has no numeric contract ID' };
  const number = readVarint(inner, 1);
  if (number.offset !== inner.length) return { type: 'UNRESOLVED', reason: 'Unexpected contract-key fields' };
  return { type: 'CONTRACT', contractId: `0.0.${number.value}` };
}

async function isContract(account, cache) {
  if (!cache.has(account)) cache.set(account, (async () => {
    for (let attempt = 0; attempt < 3; attempt++) {
      const r = await fetch(`${BASE}/contracts/${account}`, { signal: AbortSignal.timeout(12000), headers: { accept: 'application/json' } });
      if (r.status === 404) return false;
      if (r.status === 429 || r.status >= 500) { await new Promise(resolve => setTimeout(resolve, 400 * (attempt + 1))); continue; }
      if (!r.ok) throw new Error(`Unable to classify holder ${account}: HTTP ${r.status}`);
      const body = await r.json();
      if (body.contract_id !== account) throw new Error(`Contract identity mismatch for ${account}`);
      return true;
    }
    throw new Error(`Unable to classify holder ${account}: Mirror Node throttled`);
  })());
  return cache.get(account);
}
async function mapLimited(items, limit, fn) {
  const output = new Array(items.length);
  let cursor = 0;
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, async () => {
    for (;;) {
      const i = cursor++;
      if (i >= items.length) return;
      output[i] = await fn(items[i]);
    }
  }));
  return output;
}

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

async function largeHolders(tokenId, supply, excluded, contractCache) {
  let threshold = supply / 1000n; // At most 1000 balances can exceed 0.1% of supply.
  if (threshold < 1n) threshold = 1n;
  for (let pass = 0; pass < 3; pass++) {
    let next = `${BASE}/tokens/${tokenId}/balances?account.balance=gte:${threshold}&limit=100`;
    const candidates = [];
    let pages = 0;
    while (next) {
      if (++pages > 100) throw new Error('Holder query exceeded 100 pages');
      const p = await get(next, true);
      for (const x of p.balances ?? []) if (BigInt(x.balance) >= threshold) candidates.push({ account: x.account, balance: BigInt(x.balance) });
      next = p.links?.next ? new URL(p.links.next, BASE).href : null;
    }
    const unlisted = candidates.filter(x => !excluded.has(x.account));
    const classifications = await mapLimited(unlisted, 12, x => isContract(x.account, contractCache));
    const contractHolders = unlisted.filter((_, i) => classifications[i]);
    const eligible = unlisted.filter((_, i) => !classifications[i]).sort((a, b) => a.balance === b.balance ? 0 : a.balance > b.balance ? -1 : 1);
    if (eligible.length >= 10) return { top: eligible.slice(0, 10), contractHolders, threshold, candidateCount: candidates.length };
    if (threshold === 1n) break;
    threshold /= 10n;
    if (threshold < 1n) threshold = 1n;
  }
  throw new Error('Fewer than ten non-contract holders found within scan limit');
}

async function concentration(tokenId, supply, excluded, contractCache) {
  const [holders, excludedValues] = await Promise.all([
    largeHolders(tokenId, supply, excluded, contractCache),
    Promise.all([...excluded].map(async account => ({ account, balance: await excludedBalance(tokenId, account) })))
  ]);
  const excludedTotal = excludedValues.reduce((sum, x) => sum + x.balance, 0n) + holders.contractHolders.reduce((sum, x) => sum + x.balance, 0n);
  const denominator = supply - excludedTotal;
  if (denominator <= 0n) throw new Error('Excluded balances exceed supply');
  const topTotal = holders.top.reduce((sum, x) => sum + x.balance, 0n);
  return { status: 'LIVE', top10SharePct: pct(topTotal, denominator), top10: holders.top.map(x => ({ account: x.account, rawBalance: x.balance.toString() })), eligibleSupplyRaw: denominator.toString(), excluded: [...excludedValues.filter(x => x.balance > 0n).map(x => ({ account: x.account, rawBalance: x.balance.toString(), reason: 'Known pool, treasury or staking account' })), ...holders.contractHolders.map(x => ({ account: x.account, rawBalance: x.balance.toString(), reason: 'Mirror Node smart contract' }))], scannedAboveThreshold: holders.candidateCount, thresholdRaw: holders.threshold.toString(), limitation: 'Smart contracts below the scan threshold are not subtracted from the denominator', source: `${BASE}/tokens/${tokenId}/balances` };
}

export async function tokenRisks(data, at = Date.now() / 1000) {
  const pools = new Set([...knownPoolIds, ...data.pools.map(p => p.contractId)]);
  const symbols = new Map();
  const contractCache = new Map();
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
      const keyHolders = Object.fromEntries(['admin', 'wipe', 'freeze', 'pause', 'supply'].map(name => [name, supplyKeyHolder(info[`${name}_key`])]));
      const holder = keyHolders.supply;
      const stablecoin = stablecoinIssuers.get(token.id);
      if (stablecoin && info.symbol !== stablecoin.symbol) throw new Error(`Stablecoin identity mismatch for ${token.id}`);
      if (stablecoin) for (const keyHolder of Object.values(keyHolders)) {
        if (keyHolder.type === 'CONTRACT') {
          keyHolder.verifiedContract = await isContract(keyHolder.contractId, contractCache);
          if (!keyHolder.verifiedContract) throw new Error(`Issuer key holder ${keyHolder.contractId} is not a contract`);
        }
      }
      const protocol = protocolMintContracts.get(token.id);
      let protocolControlledMint = false;
      if (unlimitedMint && holder.type === 'CONTRACT' && protocol?.contractId === holder.contractId) {
        protocolControlledMint = await isContract(holder.contractId, contractCache);
        if (!protocolControlledMint) throw new Error(`Protocol mint holder ${holder.contractId} is not a contract`);
      }
      const excluded = new Set([...pools, ...stakingIds, info.treasury_account_id, ...(symbol === 'BONZO' ? bonzoExcluded : [])]);
      const holders = stablecoin ? { status: 'SKIPPED_ISSUER_CONTROLLED_STABLECOIN', top10SharePct: null, reason: 'Issuer-controlled stablecoin concentration is not a rug flag' } : token.id === '0.0.1456986' ? { status: 'SKIPPED_1_TO_1_BACKED_WRAPPER', top10SharePct: null, reason: 'WHBAR is 1:1 backed by HBAR' } : await concentration(token.id, supply, excluded, contractCache);
      const created = info.created_timestamp;
      const age = created ? ageDays(created, at) : null;
      const reasons = [];
      if (!stablecoin) {
        if (keys.wipe) reasons.push('wipe key exists');
        if (keys.freeze) reasons.push('freeze key exists');
        if (keys.pause) reasons.push('pause key exists');
        if (unlimitedMint && !protocolControlledMint) reasons.push(holder.type === 'CONTRACT' ? 'unverified contract controls unlimited minting' : 'account or multisig controls unlimited minting');
        if (holders.top10SharePct > 50) reasons.push(`top ten non-excluded holders own ${holders.top10SharePct}%`);
      }
      const status = reasons.length ? 'UNTRUSTED' : age === null || (!stablecoin && unlimitedMint && holder.type === 'UNRESOLVED') ? 'UNRESOLVED' : 'TRUSTED';
      results[symbol] = { status, trusted: status === 'TRUSTED' ? true : status === 'UNTRUSTED' ? false : null, reason: status === 'TRUSTED' ? stablecoin ? 'regulated stablecoin, issuer-controlled keys' : protocolControlledMint ? 'protocol-controlled mint (wrapper/liquid staking)' : 'No flagged keys or holder concentration above 50%' : reasons.join('; ') || holder.reason || 'Token age unavailable',
        tokenId: token.id, tokenName: info.name, tokenSymbol: info.symbol, keys, supplyType: info.supply_type, maxSupplyRaw: info.max_supply,
        unlimitedMint, keyHolders, supplyKeyHolder: { ...holder, protocol: protocolControlledMint ? protocol.protocol : null, verifiedContract: protocolControlledMint }, protocolControlledMint, issuerControlledStablecoin: !!stablecoin, issuer: stablecoin?.issuer ?? null, issuerSource: stablecoin?.source ?? null, ageDays: age, createdTimestamp: created ?? null, holders,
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
