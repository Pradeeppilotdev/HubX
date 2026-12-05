// actions.js — the "what to actually do" layer for the HubX DeFi routes.
//
// Adds an `action` object to every route (and a one-line `action.line` for
// REPORT.md) WITHOUT touching any verdict, maths, or threshold. It only reads
// the Mirror Node (slot0 / tickSpacing / QuoterV2) and the SaucerSwap rewards
// API — both read-only, gas-free eth_call/contract-call. No wallet, key, or
// transaction is ever used. A quote failure sets the quote to null with a
// quote_error and keeps the rest of the action.
//
// Contract IDs (SaucerSwap canonical, verified against the Mirror Node and the
// SaucerSwap contract-deployments doc):
//   WHBAR token          0.0.1456986   (HBAR in every LP pool is this WHBAR token)
//   WHBAR wrapper        0.0.1456985   (contract) / WhbarHelper 0.0.5808826 (deposit/unwrap)
//   V1 Router (V3)       0.0.3045981   (swap + addLiquidity / addLiquidityETH)
//   V1 Masterchef farm   0.0.1077627   (optional LP staking for V1 rewards)
//   V2 SwapRouter        0.0.3949434   (exactInput / exactOutput)
//   V2 QuoterV2          0.0.3949424   (quoteExactInput / quoteExactOutput, gas-free)
//   V2 Position Manager  0.0.4053945   (mint / increaseLiquidity / collect)
//   V2 LP NFT token      0.0.4054027   (associate before minting a position)
//   Stader stake manager 0.0.1412503   (mints HBARX; HBARX token 0.0.834116)

const MIRROR = 'https://mainnet.mirrornode.hedera.com/api/v1'; // same base run.js uses for /contracts/call (SaucerSwap docs quote example)
const WHBAR_TOKEN = '0.0.1456986';
const WHBAR_WRAPPER = '0.0.1456985';
const WHBAR_HELPER = '0.0.5808826';
const V1_ROUTER = '0.0.3045981';
const V1_MASTERCHEF = '0.0.1077627';
const V2_SWAP_ROUTER = '0.0.3949434';
const V2_QUOTER = '0.0.3949424';
const V2_POSITION_MANAGER = '0.0.4053945';
const V2_LP_NFT = '0.0.4054027';
const STADER = '0.0.1412503';
const HBARX = '0.0.834116';
const TICK_96 = 2 ** 96;
const FULL_RANGE = { tickLower: -887272, tickUpper: 887271 };
const sleep = ms => new Promise(r => setTimeout(r, ms));

// Entity 0.0.N -> EVM address: 0x + N padded to 40 hex chars (verified vs mirror evm_address).
const evm = id => '0x' + Number(String(id).split('.')[2]).toString(16).padStart(40, '0');
const words = hex => { const s = (hex || '').replace(/^0x/, ''); const o = []; for (let i = 0; i + 64 <= s.length; i += 64) o.push(BigInt('0x' + s.slice(i, i + 64))); return o; };
const int24 = w => { const b = typeof w === 'bigint' ? w : BigInt(w); return b >= (1n << 255n) ? Number(b - (1n << 256n)) : Number(b); };
const r2 = x => (Number.isFinite(x) ? Number(x.toFixed(2)) : null);
const r4 = x => (Number.isFinite(x) ? Number(x.toFixed(4)) : null);

// ---- gentle Mirror Node call with 429/5xx/transient-revert backoff + global throttle ----
let _last = 0;
async function mirrorCall(to, data, tries = 7) {
  let lastErr;
  for (let a = 0; a < tries; a++) {
    const gap = 70 - (Date.now() - _last); if (gap > 0) await sleep(gap);
    _last = Date.now();
    try {
      const r = await fetch(`${MIRROR}/contracts/call`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ block: 'latest', to, data }), signal: AbortSignal.timeout(20000) });
      const j = await r.json().catch(() => null);
      const detail = j?._status?.messages?.[0]?.detail || '';
      if (r.ok && j && j.result && j.result !== '0x') return j.result;
      // 429 / 5xx / transient EVM reverts on read-only getters are all retryable.
      const transient = r.status === 429 || r.status >= 500 || /CONTRACT_REVERT|Invalid request/i.test(detail);
      lastErr = new Error(detail || `HTTP ${r.status}`);
      if (!transient) throw lastErr;
      const ra = Number(r.headers.get('retry-after'));
      await sleep((Number.isFinite(ra) && ra > 0 ? Math.min(30, ra) : (a + 1) * 5) * 1000);
      continue;
    } catch (e) { lastErr = e; if (a === tries - 1) throw e; await sleep(Math.min(30, 2 ** a) * 1000); }
  }
  throw lastErr;
}
// V2 pool contracts are CREATE2-deployed: their EVM address is NOT derivable from the
// 0.0.N entity number. Fetch evm_address from the mirror (cheap GET, no rate-limit issues).
let _poolEvmCache = {};
const poolEvmAddr = async cid => {
  if (_poolEvmCache[cid]) return _poolEvmCache[cid];
  for (let a = 0; a < 5; a++) {
    try {
      const r = await fetch(`${MIRROR}/contracts/${cid}`, { headers: { accept: 'application/json' }, signal: AbortSignal.timeout(20000) });
      if (r.status === 429 || r.status >= 500) { await sleep(2 ** a * 1000); continue; }
      const j = await r.json();
      if (r.ok && j?.evm_address) { _poolEvmCache[cid] = j.evm_address; return j.evm_address; }
      throw new Error(`no evm_address for ${cid}`);
    } catch (e) { if (a === 4) throw e; await sleep(2 ** a * 1000); }
  }
};
// quoteExactInput(bytes path, uint256 amountIn) -> (amountOut, sqrtList, tickList, gasEstimate)
// NOTE: the deployed SaucerSwap QuoterV2 (0.0.3949424) serves quoteExactInput under
// selector 0xcdca1753 (NOT the stock Uniswap-V3 0x47985147) — verified against the
// SaucerSwap quickstart, whose live calldata returns an amountOut.
const quoteExactInput = async (baseEvm, fee, outEvm, amountInRaw, tries = 4, selectedPoolId = null) => {
  const whbar = evm(WHBAR_TOKEN).toLowerCase();
  const inAddr = baseEvm.toLowerCase() === '0x' + '0'.repeat(40) ? whbar : baseEvm.toLowerCase();
  const outAddr = outEvm.toLowerCase();
  const feeUnits = Number(fee) * 100; // bps -> hundredths of a bip, encoded as exactly 3 bytes
  if (!Number.isInteger(feeUnits) || feeUnits < 0 || feeUnits > 0xffffff) throw new Error('invalid V2 fee');
  const amount = BigInt(amountInRaw);
  if (amount <= 0n) throw new Error('quote amount must be positive');
  const path = inAddr.slice(2) + feeUnits.toString(16).padStart(6, '0') + outAddr.slice(2);
  const data = '0xcdca1753'
    + (64n).toString(16).padStart(64, '0')
    + amount.toString(16).padStart(64, '0')
    + (path.length / 2).toString(16).padStart(64, '0')
    + path.padEnd(Math.ceil(path.length / 64) * 64, '0');
  const read = async (to, calldata) => {
    const response = await fetch(`${MIRROR}/contracts/call`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ block: 'latest', to, data: calldata, estimate: false }),
      signal: AbortSignal.timeout(20000),
    });
    const body = await response.json().catch(() => null);
    if (!response.ok || !body?.result || body.result === '0x')
      throw new Error(body?._status?.messages?.[0]?.detail || `Mirror Node HTTP ${response.status}`);
    return words(body.result);
  };
  const knownHbarPools = {
    [evm('0.0.731861').toLowerCase()]: '0.0.3951117',  // SAUCE/HBAR V2
    [evm('0.0.3716059').toLowerCase()]: '0.0.5328590', // HBAR/DOVU V2
    [evm('0.0.7893707').toLowerCase()]: '0.0.9774462', // HBAR/gib V2
  };
  const poolId = selectedPoolId || (inAddr === whbar ? knownHbarPools[outAddr] : null);
  let quoterError = null;
  if (poolId !== '0.0.1461945') {
    try {
      const result = await read(evm(V2_QUOTER), data);
      if (result[0] <= 0n) throw new Error('QuoterV2 returned zero');
      return { amountOut: result[0], gasEstimate: result[3] ?? null,
        method: 'QuoterV2 quoteExactInput (Mirror Node, estimate=false)', approximation: null };
    } catch (error) { quoterError = error; }
  }
  if (!poolId) throw quoterError || new Error('no pool available for quote fallback');
  const poolAddr = await poolEvmAddr(poolId);
  const token0 = '0x' + (await read(poolAddr, '0x0dfe1681'))[0].toString(16).padStart(40, '0');
  const token1 = '0x' + (await read(poolAddr, '0xd21220a7'))[0].toString(16).padStart(40, '0');
  if (![token0, token1].includes(inAddr) || ![token0, token1].includes(outAddr) || inAddr === outAddr)
    throw new Error(`quote tokens do not match pool ${poolId}`);
  const zeroForOne = inAddr === token0;
  if (poolId === '0.0.1461945') {
    const [reserve0, reserve1] = await read(poolAddr, '0x0902f1ac');
    const reserveIn = zeroForOne ? reserve0 : reserve1;
    const reserveOut = zeroForOne ? reserve1 : reserve0;
    const effective = amount * BigInt(1000000 - feeUnits);
    const amountOut = effective * reserveOut / (reserveIn * 1000000n + effective);
    return { amountOut, gasEstimate: null, method: 'V1 constant-product reserves',
      approximation: 'reserve-snapshot estimate; pool can move before execution' };
  }
  const [sqrt, tick] = await read(poolAddr, '0x3850c7bd');
  const liquidity = (await read(poolAddr, '0x1a686502'))[0];
  const poolFee = Number((await read(poolAddr, '0xddca3f43'))[0]);
  if (poolFee !== feeUnits || !sqrt || !liquidity) throw new Error(`invalid live pool state for ${poolId}`);
  const Q96 = 1n << 96n;
  const effective = amount * BigInt(1000000 - feeUnits) / 1000000n;
  let nextSqrt, amountOut;
  if (zeroForOne) {
    const numerator = liquidity * Q96 * sqrt;
    const denominator = liquidity * Q96 + effective * sqrt;
    nextSqrt = (numerator + denominator - 1n) / denominator;
    amountOut = liquidity * (sqrt - nextSqrt) / Q96;
  } else {
    nextSqrt = sqrt + effective * Q96 / liquidity;
    amountOut = liquidity * Q96 * (nextSqrt - sqrt) / (nextSqrt * sqrt);
  }
  let crossing = 'tick crossing unknown';
  try {
    const spacing = Number((await read(poolAddr, '0xd0c93a7c'))[0]);
    const signedTick = int24(tick);
    const boundary = zeroForOne ? Math.floor(signedTick / spacing) * spacing
      : (Math.floor(signedTick / spacing) + 1) * spacing;
    const nextTick = 2 * Math.log(Number(nextSqrt) / Number(Q96)) / Math.log(1.0001);
    crossing = (zeroForOne ? nextTick <= boundary : nextTick >= boundary)
      ? 'crosses a tick boundary; actual output may differ' : 'stays inside the current tick';
  } catch (_) { /* The quote remains an approximation if tickSpacing is unavailable. */ }
  return { amountOut, gasEstimate: null, method: 'V2 slot0 + active liquidity (single-tick approximation)',
    approximation: `${crossing}; QuoterV2 unavailable: ${quoterError?.message || 'unknown error'}` };
};

// ---- helpers ----
// tokenB-per-tokenA (human units) from a V2 slot0, given the data-file ordering.
function v2PriceAB(pool, s) {
  const idA = Number(String(pool.tokenA.id).split('.')[2]), idB = Number(String(pool.tokenB.id).split('.')[2]);
  const t0IsA = idA < idB;
  const d0 = t0IsA ? pool.tokenA.decimals : pool.tokenB.decimals;
  const d1 = t0IsA ? pool.tokenB.decimals : pool.tokenA.decimals;
  const pT1PerT0 = Math.pow(Number(s.sqrtPriceX96) / TICK_96, 2) * 10 ** (d0 - d1);
  return t0IsA ? pT1PerT0 : 1 / pT1PerT0;
}
// $1,000 value-neutral split at priceAB (tokenB per tokenA). Returns USD + human amounts.
function split1000(pool, priceAB) {
  const pA = pool.tokenA.priceUsd, pB = pool.tokenB.priceUsd;
  const amtA = 1000 / (pA + priceAB * pB);
  const amtB = amtA * priceAB;
  return { a: pool.tokenA.symbol, b: pool.tokenB.symbol, aAmount: r4(amtA), bAmount: r4(amtB), aUsd: r2(amtA * pA), bUsd: r2(amtB * pB) };
}
// The balancing swap that turns a single-asset $1,000 into the pool split:
// swap the base token (prefer HBAR) into the other leg for the other leg's USD value.
function balancingSwap(pool, priceAB) {
  const A = pool.tokenA, B = pool.tokenB;
  const base = A.id === WHBAR_TOKEN ? A : B.id === WHBAR_TOKEN ? B : A;
  const other = base === A ? B : A;
  const split = split1000(pool, priceAB);
  const otherUsd = other === A ? split.aUsd : split.bUsd;
  const baseUnits = otherUsd / base.priceUsd;
  return {
    baseObj: base, otherObj: other,
    base: base.symbol, baseId: base.id, baseDec: base.decimals,
    other: other.symbol, otherId: other.id, otherDec: other.decimals,
    otherUsd: r2(otherUsd), baseUnits: r4(baseUnits),
  };
}

function rangeFor(version, selected, tick, tickSpacing) {
  if (version !== 'v2') return { kind: 'full', note: 'V1 only supports full-range liquidity' };
  if (selected === 'full-range') return { kind: 'full', ticks: { ...FULL_RANGE }, note: 'Full range: the whole price spectrum (tick -887272..887271); no range-exit risk, but fees are spread over the entire range' };
  // managed +/-20%: widen a 20% move out to the nearest usable tick multiple.
  const delta = Math.ceil(Math.log(1.2) / Math.log(1.0001) / tickSpacing) * tickSpacing;
  return { kind: 'managed-20pct', ticks: { tickLower: tick - delta, tickUpper: tick + delta }, priceFactor: { lower: r4(Math.pow(1.0001, -delta)), upper: r4(Math.pow(1.0001, delta)) }, note: 'Managed +/-20%: recenters when a swap reaches +/-16% (4% buffer); price leaving the range stops fee accrual until recentered' };
}

function expected(route) {
  const w30 = route.readings?.windows?.d30 || {}, w60 = route.readings?.windows?.d60 || {};
  return { d30: { netVsHoldPct: w30.netVsHoldPct, netVsHoldAprPct: w30.netVsHoldAprPct, feeAprPct: w30.feeAprPct, rewardAprPct: w30.rewardAprPct }, d60: { netVsHoldPct: w60.netVsHoldPct, netVsHoldAprPct: w60.netVsHoldAprPct } };
}
function isLariPool(route) { return ['LIVE_ESTIMATE', 'LIVE_ZERO', 'INPUT_ESTIMATE'].includes(route.readings?.reward?.status); }

// ---- LP pool action (TOP_PICK / SUPPLY) ----
async function lpAction(pool, route, ctx, quoteFailures) {
  const version = (pool.version || 'v1').toLowerCase();
  const selected = route.readings?.strategy?.selected || 'full-range';
  const feeTierPct = r2(pool.feeBps / 100);
  const venue = version === 'v1' ? 'SaucerSwap V1' : 'SaucerSwap V2';
  const poolLiq = route.readings?.currentLiquidity?.status === 'LIVE_BALANCES_SNAPSHOT_PRICES'
    ? route.readings.currentLiquidity.liquidityUsd : null;
  const maxDeposit = poolLiq > 0 ? r2(poolLiq * 0.10) : null;
  const tokens = { [pool.tokenA.symbol]: pool.tokenA.id, [pool.tokenB.symbol]: pool.tokenB.id };

  let priceAB, priceSource, slot = null, spacing = null, range;
  let tokEvm = {}; // symbol -> real EVM address from the pool's token0()/token1()
  if (version === 'v2') {
    try {
      const pAddr = await poolEvmAddr(pool.contractId);
      const [slotRes, spacingRes, t0w, t1w] = [
        await mirrorCall(pAddr, '0x3850c7bd'), // slot0()
        await mirrorCall(pAddr, '0xd0c93a7c'), // tickSpacing()
        await mirrorCall(pAddr, '0x0dfe1681'), // token0()
        await mirrorCall(pAddr, '0xd21220a7'), // token1()
      ];
      const sw = words(slotRes);
      slot = { sqrtPriceX96: sw[0], tick: int24(sw[1]) };
      spacing = Number(words(spacingRes)[0]);
      const idA = Number(String(pool.tokenA.id).split('.')[2]), idB = Number(String(pool.tokenB.id).split('.')[2]);
      const t0Addr = '0x' + words(t0w)[0].toString(16).padStart(40, '0');
      const t1Addr = '0x' + words(t1w)[0].toString(16).padStart(40, '0');
      // token0 is always the lower entity id
      if (idA < idB) { tokEvm[pool.tokenA.symbol] = t0Addr; tokEvm[pool.tokenB.symbol] = t1Addr; }
      else { tokEvm[pool.tokenA.symbol] = t1Addr; tokEvm[pool.tokenB.symbol] = t0Addr; }
      priceAB = v2PriceAB(pool, slot);
      priceSource = 'live slot0 ratio (Mirror Node), valued at backfill USD prices';
    } catch (e) {
      priceAB = pool.tokenA.priceUsd / pool.tokenB.priceUsd;
      priceSource = `backfill USD price (slot0 unavailable: ${e.message})`;
    }
  } else {
    priceAB = pool.tokenA.priceUsd / pool.tokenB.priceUsd;
    priceSource = 'backfill USD price (V1 has no slot0)';
  }
  range = rangeFor(version, selected, slot?.tick ?? null, spacing);
  // Managed-range price bounds in tokenB-per-tokenA (the pool's own price units).
  range.lower_px = range.kind === 'managed-20pct' ? r4(priceAB * range.priceFactor.lower) : null;
  range.upper_px = range.kind === 'managed-20pct' ? r4(priceAB * range.priceFactor.upper) : null;
  const split = split1000(pool, priceAB);
  const bal = balancingSwap(pool, priceAB);

  // live read-only quote for the balancing swap (base -> other) on $1,000.
  let swapQuote = { status: 'SKIPPED', direction: `${bal.base} -> ${bal.other}`, quote: null, reason: 'V1 pool; use the V1 router getAmountsOut for an exact V1 quote' };
  if (version === 'v2') {
    try {
      const baseAddr = tokEvm[bal.base] || evm(WHBAR_TOKEN);
      const outAddr = tokEvm[bal.other] || evm(bal.otherId);
      const amountInRaw = Math.round(bal.baseUnits * 10 ** bal.baseDec);
      const q = await quoteExactInput(baseAddr, pool.feeBps, outAddr, amountInRaw, 4);
      const outHuman = Number(q.amountOut) / 10 ** bal.otherDec;
      const inHuman = amountInRaw / 10 ** bal.baseDec;
      swapQuote = {
        status: 'LIVE', quoter: V2_QUOTER, direction: `${bal.base} -> ${bal.other}`, method: q.method,
        approximation: q.approximation,
        quote: {
          feePct: feeTierPct,
          amountIn: r4(inHuman), amountInUsd: r2(inHuman * bal.baseObj.priceUsd),
          amountOut: r4(outHuman), amountOutUsd: r2(outHuman * bal.otherObj.priceUsd),
          impliedPrice_tokenOut_per_tokenIn: r4(inHuman > 0 ? outHuman / inHuman : null),
          gasEstimate: q.gasEstimate !== null ? Number(q.gasEstimate) : null, ts: new Date().toISOString(),
        },
      };
    } catch (e) {
      swapQuote = { status: 'ERROR', quoter: V2_QUOTER, direction: `${bal.base} -> ${bal.other}`, quote: null, quote_error: e.message };
      quoteFailures.push({ route: route.id, quote: `${bal.base} -> ${bal.other}`, error: e.message });
    }
  }

  const manager = version === 'v2' ? V2_POSITION_MANAGER : V1_ROUTER;
  const steps = version === 'v2'
    ? [
      `Associate the HTS tokens (${pool.tokenA.symbol} ${pool.tokenA.id}, ${pool.tokenB.symbol} ${pool.tokenB.id}) and the V2 LP-NFT ${V2_LP_NFT} to your account.`,
      `If you hold native HBAR, wrap to WHBAR ${WHBAR_TOKEN} first (WhbarHelper ${WHBAR_HELPER} deposit, 1:1); pools only accept the WHBAR token.`,
      `If you are short one leg, run the balancing swap (${bal.base} -> ${bal.other}) via V2 SwapRouter ${V2_SWAP_ROUTER} exactInput — see swap_quote.`,
      `Approve both tokens to the V2 Position Manager ${manager}.`,
      `Add liquidity: call mint(MintParams{token0,token1,fee:${pool.feeBps},tickLower,tickUpper,amount0Desired,amount1Desired,amount0Min,amount1Min,recipient,deadline}) on ${manager}; for a WHBAR leg add the HBAR amount to setPayableAmount and multicall mint + refundETH. Range: ${range.kind === 'full' ? 'full (-887272..887271)' : `managed ${range.ticks.tickLower}..${range.ticks.tickUpper}`}.`,
      ...(isLariPool(route) ? [`LARI rewards accrue on the position proportional to your in-range liquidity-hours; swap fees accrue continuously. Claim swap fees anytime via collect() on ${manager}; LARI is claimed after the epoch closes (the epoch airdrop is published, then claimed in the SaucerSwap app).`] : []),
    ]
    : [
      `Associate the HTS tokens (${pool.tokenA.symbol} ${pool.tokenA.id}, ${pool.tokenB.symbol} ${pool.tokenB.id}) and the V1 LP token to your account.`,
      `If you hold native HBAR, wrap to WHBAR ${WHBAR_TOKEN} (WhbarHelper ${WHBAR_HELPER} deposit, 1:1).`,
      `If you are short one leg, run the balancing swap (${bal.base} -> ${bal.other}) via V1 Router ${V1_ROUTER} (getAmountsOut for the exact V1 quote).`,
      `Approve both tokens to the V1 Router ${manager}.`,
      `Add liquidity: addLiquidity(tokenA,tokenB,amountA,amountB,...) on ${manager} (or addLiquidityETH if the HBAR leg is funded directly); V1 is constant-product, so supply at the current pool ratio for a balanced position.`,
      ...(isLariPool(route) ? [] : ['Optional: stake the V1 LP token in the Masterchef farm ' + V1_MASTERCHEF + ' to earn SAUCE/HBAR farm rewards (harvest with pendingSauce/pendingHbar + withdraw).']),
    ];

  const exitWhen = version === 'v2' && selected === 'managed-range'
    ? 'price leaves the +/-20% range (recenter threshold at +/-16%) and fees stop accruing, or 30d net APR vs hold turns negative, or a token becomes untrusted / a stablecoin depeg > 0.50%'
    : '30d net APR vs hold turns negative (fees + rewards no longer cover IL), a token becomes untrusted, or a stablecoin depeg exceeds 0.50%';
  const riskNote = `${version === 'v2' && selected === 'managed-range' ? 'Range-exit' : 'Full-range IL'} + ${[pool.tokenA.symbol, pool.tokenB.symbol].join('/')} token price risk; keep the deposit under ${maxDeposit ? '$' + maxDeposit.toLocaleString() : '10% of pool liquidity'} to avoid diluting your own yield.`;

  const action = {
    kind: 'supply',
    venue, poolId: pool.contractId, version, feeTierPct,
    tokens,
    range: { kind: range.kind, lower_px: range.lower_px, upper_px: range.upper_px, ticks: range.ticks, note: range.note },
    deposit_split: { basis: '$1,000 at ' + priceSource, [pool.tokenA.symbol]: { amount: split.aAmount, usd: split.aUsd }, [pool.tokenB.symbol]: { amount: split.bAmount, usd: split.bUsd }, price_tokenB_per_tokenA: r4(priceAB) },
    steps,
    swap_quote: swapQuote,
    max_deposit_usd: maxDeposit,
    max_deposit_note: 'Largest deposit kept under 10% of current pool liquidity; above that your own supply dilutes the fee/reward yield you would capture.',
    expected: expected(route),
    exit_when: exitWhen,
    risk_note: riskNote,
  };
  action.line = `${venue} ${range.kind === 'full' ? 'full-range' : 'managed +/-20%'} supply: ~$${split.aUsd} ${pool.tokenA.symbol} + ~$${split.bUsd} ${pool.tokenB.symbol} per $1,000${maxDeposit ? `; <=$${maxDeposit.toLocaleString()}` : ''}; ${swapQuote.status === 'LIVE' ? `quote ${swapQuote.direction} OK` : swapQuote.status === 'ERROR' ? `quote ${swapQuote.direction} FAILED (${swapQuote.quote_error})` : `quote ${swapQuote.direction} skipped`}`;
  return action;
}

// ---- HBARX (Stader) staking action (SUPPLY) ----
function hbarxAction(route, ctx) {
  const rate = ctx.stader;
  const rateLive = rate?.status === 'LIVE';
  const rateVal = rateLive ? rate.hbarPerHbarx : null;
  const action = {
    kind: 'stake',
    venue: 'Stader (Hedera)',
    stakingContract: STADER,
    contractConfirmed: `Confirmed ${STADER} mints HBARX: the HBARX token's on-chain supply key AND treasury_account both point to ${STADER}, and it answers getExchangeRate() (0xe6aa216c). The other candidate 0.0.2917554 returns 404 on the Mirror Node (no such contract).`,
    token: { symbol: 'HBARX', id: HBARX, decimals: 8 },
    exchangeRate: { hbarPerHbarx: rateVal, status: rateLive ? 'LIVE (getExchangeRate, Mirror Node)' : `UNVERIFIED (${rate?.reason || 'unavailable'})` },
    steps: [
      `Associate HBARX ${HBARX} to your account.`,
      `Stake native HBAR by calling the Stader stake manager ${STADER} (a direct mint at the live HBAR->HBARX rate${rateLive ? ` of ${rateVal}` : ''}); no DEX swap or price impact on entry.`,
      `Exit: request an unstake on ${STADER}; HBARX burns to HBAR after the 24h unbonding with 0 fee. Selling HBARX on the HBARX/HBAR pool is an optional alternative.`,
    ],
    unbonding: { hours: 24, feePct: 0, note: '24h unstake is free; exchange-rate appreciation already nets out Stader\u2019s reward fee' },
    expected: expected(route),
    exit_when: 'realized 30d HBARX APR falls to or below the native staking benchmark, or HBARX becomes untrusted',
    risk_note: 'Liquid-staking token risk: value is HBAR plus Stader staking yield; 24h lock on exit, smart-contract risk on the mint/exit contracts.',
  };
  action.line = `Stader ${STADER}: stake HBAR for HBARX at ${rateVal ?? 'UNVERIFIED'} HBAR/HBARX; free 24h unstake; ${route.readings?.windows?.d30?.netVsHoldAprPct ?? '—'}% 30d net APR vs hold`;
  return action;
}

// ---- WAIT / AVOID / STAY_PUT ----
function waitAction(route, ctx) {
  const r = route.readings || {};
  const net30 = r.windows?.d30?.netVsHoldAprPct;
  const bench = ctx.benchmarkApr;
  let watch, trigger;
  if (route.id === 'native-hbar-staking') { watch = 'A pool or HBARX route clears the native benchmark'; trigger = `route 30d net APR vs hold > ${bench}% (current native)`; }
  else if (net30 !== null && typeof net30 === 'number') { watch = `30d net APR vs hold rises above the staking benchmark (${bench}%)`; trigger = `30d net APR vs hold > ${bench}% (currently ${net30}%)`; }
  else if (r.status === 'PENDING_DATA') { watch = 'Returns/liquidity/trust evidence gets verified'; trigger = 'verified 30d net return above the staking benchmark with trusted tokens'; }
  else { watch = route.reason; trigger = 'verdict flips to SUPPLY/TOP_PICK on the next hourly refresh'; }
  const action = { kind: 'wait', watch, trigger };
  action.line = `WATCH: ${watch}. Trigger: ${trigger}.`;
  return action;
}
function avoidAction(route, ctx) {
  const r = route.readings || {};
  const net30 = r.windows?.d30?.netVsHoldAprPct;
  const why = route.reason;
  const ifHolding = route.id === 'bonzo-lend' ? 'withdraw' : route.id === 'hliquity' ? 'withdraw (and revoke any token allowances to the flagged contracts)'
    : (net30 !== null && typeof net30 === 'number' && net30 <= -5) ? 'withdraw' : 'reduce';
  const action = { kind: 'avoid', instruction: 'do not enter', if_holding: ifHolding, why };
  action.line = `AVOID — do not enter. ${ifHolding === 'withdraw' ? 'If holding: withdraw.' : 'If holding: reduce.'} Why: ${why}.`;
  return action;
}
function stayPutAction(route, ctx) {
  const bench = ctx.benchmarkApr;
  const action = { kind: 'stay_put', if_holding: 'keep', note: 'Nothing currently beats native HBAR staking, so stay put in it.', would_move_when: `a route's 30d net APR vs hold clears the ${bench}% native benchmark on a trusted, liquid pool` };
  action.line = `STAY PUT — keep native HBAR staking; move only when a route beats ${bench}%.`;
  return action;
}

// ---- entry point ----
export async function applyActions(routes, ctx) {
  const quoteFailures = [];
  for (const route of routes) {
    try {
      const pool = ctx.data?.pools?.find(p => route.id === `lp-${p.contractId}`);
      switch (route.label) {
        case 'TOP_PICK':
        case 'SUPPLY':
          route.action = route.id === 'stader-hbarx' ? hbarxAction(route, ctx) : pool ? await lpAction(pool, route, ctx, quoteFailures) : { kind: 'supply', line: 'SUPPLY (no pool metadata)' };
          break;
        case 'WAIT':
          route.action = waitAction(route, ctx);
          break;
        case 'AVOID':
          route.action = avoidAction(route, ctx);
          break;
        case 'STAY_PUT':
          route.action = stayPutAction(route, ctx);
          break;
        default:
          route.action = null; // NO_DATA / anything else
      }
    } catch (e) {
      route.action = { kind: 'error', line: `ACTION ERROR: ${e.message}`, quote_error: e.message };
      quoteFailures.push({ route: route.id, quote: 'action-build', error: e.message });
    }
  }
  return quoteFailures;
}
export function actionSection(routes) {
  const lines = ['', '## Actions (what to actually do)', '', 'HubX never executes or signs anything; these are instructions plus read-only quotes. Actions refresh hourly with the verdicts.'];
  routes.forEach((r, i) => {
    if (!r.action) { lines.push(`${i + 1}. **${r.asset}** (${r.label}) — no action (NO_DATA).`); return; }
    lines.push(`${i + 1}. **${r.asset}** (${r.label}) — ${r.action.line}`);
  });
  lines.push('', 'Full per-route action objects (venue, tokens, range/ticks, $1,000 deposit split, steps, read-only swap quote, max deposit, expected 30d/60d, exit condition, risk note) are in `routes.json` under each route\u2019s `action` field.');
  return lines.join('\n');
}
