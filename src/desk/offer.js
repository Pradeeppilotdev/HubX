export const MARKET_PATH = '/v1/market';
export const VERDICT_PATH = '/verdict';
export const PAYMENT_NETWORK = 'hedera:testnet';
export const TESTNET_USDC = '0.0.429274';
export const BRIEF_PRICE_ATOMIC = '10000';

export function requireHttpsOrigin(value) {
  const url = URL.canParse(value) ? new URL(value) : null;
  if (!url || url.protocol !== 'https:' || url.username || url.password
    || url.pathname !== '/' || url.search || url.hash) {
    throw new Error('Use an HTTPS desk origin without a path, credentials, query, or fragment');
  }
  return url.origin;
}
