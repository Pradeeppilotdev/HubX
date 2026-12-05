export const MARKET_PATH = '/v1/market';
export const VERDICT_PATH = '/verdict';
export const TESTNET_USDC = '0.0.429274';
export const MAINNET_USDC = '0.0.456858';

// Payment rail is selectable per deployment: testnet (x402.org facilitator,
// default) or mainnet (Blocky402 facilitator, real USDC revenue).
export const PAYMENT_NETWORK = process.env.HUBX_PAYMENT_NETWORK ?? 'hedera:testnet';
if (PAYMENT_NETWORK !== 'hedera:testnet' && PAYMENT_NETWORK !== 'hedera:mainnet') {
  throw new Error('HUBX_PAYMENT_NETWORK must be hedera:testnet or hedera:mainnet');
}
export const PAYMENT_ASSET = PAYMENT_NETWORK === 'hedera:mainnet' ? MAINNET_USDC : TESTNET_USDC;
export const BRIEF_PRICE_ATOMIC = '10000';

export function requireHttpsOrigin(value) {
  const url = URL.canParse(value) ? new URL(value) : null;
  if (!url || url.protocol !== 'https:' || url.username || url.password
    || url.pathname !== '/' || url.search || url.hash) {
    throw new Error('Use an HTTPS desk origin without a path, credentials, query, or fragment');
  }
  return url.origin;
}
