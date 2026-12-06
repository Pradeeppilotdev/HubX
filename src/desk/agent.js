import { ContractCallQuery, ContractExecuteTransaction, Hbar, TokenAssociateTransaction } from '@hiero-ledger/sdk';
import { aggregateBooks } from './books.js';
import { BRIEF_PRICE_ATOMIC, PAYMENT_ASSET } from './offer.js';

// SaucerSwap V2 on Hedera testnet (bytecode-verified Uniswap V3 SwapRouter).
// The liquid WHBAR/USDC fee-3000 pool is 0.0.9283328 (USDC here is the
// SaucerSwap testnet pool token 0.0.5449, distinct from x402 payment USDC).
export const TESTNET_V2 = {
  routerId: '0.0.1414040',
  poolId: '0.0.9283328',
  whbarId: '0.0.15058',
  poolUsdcId: '0.0.5449',
  fee: 3000,
};

export const GUARDS = {
  maxTradeHbar: 2,
  maxTreasuryPct: 10,
  maxVerdictAgeMs: 7 * 24 * 60 * 60 * 1000,
  slippageBps: 200,
};

const EXECUTE_LABELS = new Set(['TOP_PICK', 'SUPPLY']);

/**
 * Deterministic guardrail decision. The verdict engine decides *whether* a
 * pool deserves capital; this function decides whether the trader agent may
 * act on it, and at what maximum size. It never executes anything itself.
 */
export function decide({ verdictLabel, verdictAsOf, nowMs = Date.now(), treasuryHbar, requestedHbar, guards = GUARDS, oracleStatus = null }) {
  const reject = (reason, extra = {}) => ({ action: 'reject', reason, verdictLabel, ...extra });
  if (oracleStatus === 'BLOCK') return reject('oracle_divergence_block');
  if (!EXECUTE_LABELS.has(verdictLabel)) {
    return reject(verdictLabel === 'AVOID' ? 'verdict_avoid' : 'verdict_wait');
  }
  const asOfMs = Date.parse(verdictAsOf ?? '');
  if (!Number.isFinite(asOfMs) || nowMs - asOfMs > guards.maxVerdictAgeMs) {
    return reject('stale_verdict', { verdictAsOf: verdictAsOf ?? null });
  }
  if (!(treasuryHbar > 0)) return reject('empty_treasury');
  const capHbar = Math.min(guards.maxTradeHbar, (treasuryHbar * guards.maxTreasuryPct) / 100);
  if (!(requestedHbar > 0)) return reject('invalid_size');
  if (requestedHbar > capHbar) return reject('size_exceeds_guardrail', { requestedHbar, capHbar });
  return { action: 'trade', reason: 'verdict_supply', verdictLabel, amountHbar: requestedHbar, capHbar };
}

const word = (hex) => hex.padStart(64, '0');
const addressWord = (evm) => {
  if (!/^0x[0-9a-fA-F]{40}$/.test(evm)) throw new Error(`Bad EVM address ${evm}`);
  return word(evm.slice(2).toLowerCase());
};

/** ABI-encode SwapRouter.exactInputSingle(tuple) — all-static tuple, no offset. */
export function encodeExactInputSingle({ tokenInEvm, tokenOutEvm, fee, recipientEvm, deadline, amountIn, amountOutMinimum }) {
  const data = '414bf389'
    + addressWord(tokenInEvm)
    + addressWord(tokenOutEvm)
    + word(BigInt(fee).toString(16))
    + addressWord(recipientEvm)
    + word(BigInt(deadline).toString(16))
    + word(BigInt(amountIn).toString(16))
    + word(BigInt(amountOutMinimum).toString(16))
    + word('0');
  return Buffer.from(data, 'hex');
}

export function idToEvm(id) {
  return `0x${BigInt(id.split('.')[2]).toString(16).padStart(40, '0')}`;
}

/** sqrtPriceX96 (first slot0 word) -> USD per HBAR for the WHBAR/USDC pool. */
export function priceUsdPerHbarFromSqrt(sqrtPriceX96) {
  const sqrt = Number(sqrtPriceX96) / 2 ** 96;
  const rawPrice = sqrt * sqrt; // WHBAR raw (8dp) per USDC raw (6dp)
  const price = 100 / rawPrice;
  if (!Number.isFinite(price) || price <= 0) throw new Error('Invalid pool price from slot0');
  return price;
}

/** True when the Mirror Node shows `tokenId` associated to `accountId`; false if unknown (caller then associates). */
export async function isTokenAssociated(mirrorBase, accountId, tokenId, fetchImpl = fetch) {
  try {
    const response = await fetchImpl(`${mirrorBase}/accounts/${accountId}/tokens?token.id=${tokenId}&limit=1`);
    if (!response.ok) return false;
    const body = await response.json();
    return (body.tokens ?? []).some((entry) => entry.token_id === tokenId);
  } catch {
    return false;
  }
}

async function poolUsdcRaw(mirrorBase, accountId, fetchImpl = fetch) {
  const response = await fetchImpl(`${mirrorBase}/accounts/${accountId}?transactions=false`);
  if (!response.ok) throw new Error(`Mirror Node account read failed: HTTP ${response.status}`);
  const body = await response.json();
  const token = (body.balance?.tokens ?? []).find((entry) => entry.token_id === TESTNET_V2.poolUsdcId);
  return { hbarTinybars: BigInt(body.balance?.balance ?? 0), usdcRaw: BigInt(token?.balance ?? 0) };
}

/**
 * Execute one guarded HBAR -> pool-USDC swap on SaucerSwap V2 testnet.
 * `client` must be operated by the buyer account that funds the swap.
 */
export async function executeTestnetSwap({
  client, buyerId, hbarAmount, slippageBps = GUARDS.slippageBps,
  mirrorBase = 'https://testnet.mirrornode.hedera.com/api/v1', fetchImpl = fetch, readBalances = null, isAssociated = null,
}) {
  // An association attempt is charged (~1 HBAR) even when it fails as
  // TOKEN_ALREADY_ASSOCIATED, so ask the free Mirror Node first.
  const associated = await (isAssociated ?? ((accountId) => isTokenAssociated(mirrorBase, accountId, TESTNET_V2.poolUsdcId, fetchImpl)))(buyerId);
  if (!associated) {
    try {
      const associate = new TokenAssociateTransaction().setAccountId(buyerId).setTokenIds([TESTNET_V2.poolUsdcId]);
      await (await associate.execute(client)).getReceipt(client);
    } catch (error) {
      if (error.status?.toString() !== 'TOKEN_ALREADY_ASSOCIATED_TO_ACCOUNT') throw error;
    }
  }
  const slot0 = await new ContractCallQuery().setContractId(TESTNET_V2.poolId).setGas(100_000).setFunction('slot0').execute(client);
  const bytes = slot0.asBytes();
  const sqrtPriceX96 = BigInt(`0x${Buffer.from(bytes.subarray(0, 32)).toString('hex')}`);
  const priceUsdPerHbar = priceUsdPerHbarFromSqrt(sqrtPriceX96);

  const tinybars = BigInt(Math.round(hbarAmount * 1e8));
  const expectedUsdcRaw = (tinybars * BigInt(Math.round(priceUsdPerHbar * 1e6))) / 100000000n;
  const minOut = (expectedUsdcRaw * BigInt(10_000 - slippageBps)) / 10000n;
  const readBalancesFn = readBalances ?? ((accountId) => poolUsdcRaw(mirrorBase, accountId, fetchImpl));
  const before = await readBalancesFn(buyerId);

  const calldata = encodeExactInputSingle({
    tokenInEvm: idToEvm(TESTNET_V2.whbarId),
    tokenOutEvm: idToEvm(TESTNET_V2.poolUsdcId),
    fee: TESTNET_V2.fee,
    recipientEvm: idToEvm(buyerId),
    deadline: Math.floor(Date.now() / 1000) + 600,
    amountIn: tinybars,
    amountOutMinimum: minOut,
  });
  const transaction = await new ContractExecuteTransaction()
    .setContractId(TESTNET_V2.routerId)
    .setGas(300_000)
    .setPayableAmount(Hbar.fromTinybars(tinybars))
    .setFunctionParameters(calldata)
    .execute(client);
  const receipt = await transaction.getReceipt(client);
  const status = receipt.status.toString();
  if (status !== 'SUCCESS') throw new Error(`Swap failed with status ${status}`);

  let after = before;
  for (let attempt = 0; attempt < 9 && after.usdcRaw === before.usdcRaw; attempt++) {
    await new Promise((resolve) => setTimeout(resolve, 2000));
    after = await readBalancesFn(buyerId);
  }
  return {
    status,
    transactionId: transaction.transactionId.toString(),
    amountInHbar: hbarAmount,
    priceUsdPerHbar,
    expectedUsdcRaw: expectedUsdcRaw.toString(),
    minOutRaw: minOut.toString(),
    amountOutUsdcRaw: (after.usdcRaw - before.usdcRaw).toString(),
  };
}

export async function readTreasuryHbar({ mirrorBase = 'https://testnet.mirrornode.hedera.com/api/v1', accountId, fetchImpl = fetch }) {
  const { hbarTinybars } = await poolUsdcRaw(mirrorBase, accountId, fetchImpl);
  return Number(hbarTinybars) / 1e8;
}

/**
 * Prompt for the paid inference rationale. The model may *propose* a bounded
 * action (supply/refuse + amount within the client budget); deterministic
 * guardrails in decide() remain the final authority — the model can only
 * make the agent more conservative, never override a guardrail.
 */
export function buildInferencePrompt({ poolId, asset, verdict, reason, budgetHbar, maxLossPct = null }) {
  const rules = maxLossPct ? ` Client rules: budget ${budgetHbar} HBAR, max loss ${maxLossPct}%.` : '';
  return [
    { role: 'system', content: 'You are a concise risk analyst for an autonomous Hedera liquidity trader. Respond with ONLY a JSON object: {"action":"supply"|"refuse","amountHbar":<number>,"reason":"<at most 20 words>"}. amountHbar must be between 0 and the client budget. Choosing refuse is always safe.' },
    { role: 'user', content: `Pool ${asset} (${poolId}) verdict ${verdict}. Engine reason: ${reason}.${rules} Budget: ${budgetHbar} HBAR. Recommend supply (with amount) or refuse.` },
  ];
}

/** Parse the model's bounded proposal; anything malformed → nulls (no-op). */
export function parseLlmAction(text) {
  try {
    const start = String(text).indexOf('{');
    const end = String(text).lastIndexOf('}');
    if (start < 0 || end <= start) return { llmAction: null, llmAmountHbar: null, llmReason: null };
    const parsed = JSON.parse(String(text).slice(start, end + 1));
    const amount = Number(parsed.amountHbar);
    return {
      llmAction: parsed.action === 'supply' || parsed.action === 'refuse' ? parsed.action : null,
      llmAmountHbar: Number.isFinite(amount) && amount > 0 ? amount : null,
      llmReason: typeof parsed.reason === 'string' ? parsed.reason.slice(0, 120) : null,
    };
  } catch {
    return { llmAction: null, llmAmountHbar: null, llmReason: null };
  }
}

/**
 * Full agent loop: pay for a verdict (x402), decide under guardrails, act.
 * Dependencies are injected so tests can drive every branch offline.
 */
export async function runAgent({
  poolId, requestedHbar = 0.1, dryRun = false, nowMs = Date.now(),
  buyVerdictFn, readLocalVerdict, getTreasuryHbar, executeSwap, logLedger, buyInference = null,
}) {
  if (dryRun) {
    const route = await readLocalVerdict(poolId);
    if (!route) throw new Error(`No saved verdict for pool ${poolId}`);
    const treasuryHbar = await getTreasuryHbar();
    const decision = decide({ verdictLabel: route.label, verdictAsOf: route.ts, nowMs, treasuryHbar, requestedHbar });
    return { mode: 'dry-run', poolId, verdict: route.label, verdictAsOf: route.ts, treasuryHbar, decision };
  }

  const purchase = await buyVerdictFn(poolId);
  const resource = purchase.verdict;
  const route = resource.route;
  const amountAtomic = purchase.settlement?.amount ?? BRIEF_PRICE_ATOMIC;
  const events = [];

  // The desk books the matching fee_in on settlement (seller side); the
  // trader books its cost_out here — one purchase, one income, one expense.
  events.push(await logLedger({
    type: 'cost_out',
    details: { actor: 'hubx-trader', kind: 'verdict_purchase', poolId, amountAtomic, asset: PAYMENT_ASSET, paymentTransaction: purchase.settlement.transaction },
  }));

  // Optional paid inference (e.g. Rhizo over x402): the trader buys a model
  // proposal (bounded action + amount). Guardrails stay authoritative: a
  // model "refuse" or smaller amount can only tighten the decision, never
  // override a label/oracle/size/freshness guard. Failure never blocks.
  let inference = null;
  let inferenceError = null;
  if (buyInference) {
    try {
      const bought = await buyInference({ poolId, verdict: route.label, reason: route.reason, asset: route.asset });
      inference = {
        model: bought.model,
        text: String(bought.text ?? '').slice(0, 280),
        llmAction: bought.llmAction ?? null,
        llmAmountHbar: bought.llmAmountHbar ?? null,
        llmReason: bought.llmReason ?? null,
        amountAtomic: bought.amountAtomic,
        asset: bought.asset,
        transaction: bought.settlement?.transaction ?? null,
      };
      if (inference.transaction) {
        events.push(await logLedger({
          type: 'cost_out',
          details: { actor: 'hubx-trader', kind: 'inference_purchase', provider: 'rhizo', model: bought.model, amountAtomic: bought.amountAtomic, asset: bought.asset, ...(inference.llmAction ? { llmAction: inference.llmAction } : {}), paymentTransaction: inference.transaction },
        }));
      }
    } catch (error) {
      inferenceError = error.message;
    }
  }

  const effectiveRequestedHbar = inference?.llmAmountHbar
    ? Math.min(requestedHbar, inference.llmAmountHbar)
    : requestedHbar;
  const treasuryHbar = await getTreasuryHbar();
  let decision = decide({
    verdictLabel: route.label, verdictAsOf: route.ts, nowMs, treasuryHbar, requestedHbar: effectiveRequestedHbar,
    oracleStatus: resource.oracleCheck?.status ?? null,
  });
  if (decision.action === 'trade' && inference?.llmAction === 'refuse') {
    decision = { ...decision, action: 'reject', reason: 'llm_refused' };
  }

  let swap = null;
  let swapError = null;
  if (decision.action === 'trade') {
    try {
      swap = await executeSwap(decision.amountHbar);
      events.push(await logLedger({
        type: 'trade',
        details: { actor: 'hubx-trader', status: 'EXECUTED', poolId, verdict: route.label, amountInHbar: decision.amountHbar, amountOutUsdcRaw: swap.amountOutUsdcRaw, priceUsdPerHbar: swap.priceUsdPerHbar, swapTransaction: swap.transactionId },
      }));
    } catch (error) {
      swapError = error.message;
      events.push(await logLedger({
        type: 'trade',
        details: { actor: 'hubx-trader', status: 'REJECTED', poolId, verdict: route.label, reason: 'execution_failed', error: error.message.slice(0, 160), amountInHbar: decision.amountHbar },
      }));
    }
  } else {
    events.push(await logLedger({
      type: 'trade',
      details: { actor: 'hubx-trader', status: 'REJECTED', poolId, verdict: route.label, reason: decision.reason, requestedHbar },
    }));
  }

  return {
    mode: 'live', poolId, verdict: resource.verdict, routeId: route.id,
    settlementTransaction: purchase.settlement.transaction,
    treasuryHbar, decision, swap, swapError, inference, inferenceError,
    // The verdict scores a mainnet route; execution is a testnet swap on a
    // separate demonstration pool — labeled as such everywhere it surfaces.
    verdictMarket: 'mainnet (scored route)',
    executionPoolId: swap ? TESTNET_V2.poolId : null,
    executionVenue: swap ? 'saucerswap-v2-testnet' : 'none',
    ledgerSequences: events.map((event) => event.sequence),
  };
}

export { aggregateBooks };
