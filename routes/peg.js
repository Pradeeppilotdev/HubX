export const STABLECOIN_IDS = new Set(['0.0.456858', '0.0.10282787']);
export const PEG_WARNING_PCT = 0.30;
export const PEG_BLOCK_PCT = 0.50;

export function pegReading(token) {
  const price = token.priceUsd;
  if (typeof price !== 'number' || !Number.isFinite(price) || price <= 0) return { status: 'UNRESOLVED', priceUsd: null, deviationPct: null, reason: 'Pool USD price is unavailable' };
  const deviationPct = Number((Math.abs(price - 1) * 100).toFixed(6));
  return { status: deviationPct >= PEG_BLOCK_PCT ? 'BLOCK' : deviationPct >= PEG_WARNING_PCT ? 'WARNING' : 'OK', priceUsd: Number(price.toFixed(8)), deviationPct, signedDeviationPct: Number(((price - 1) * 100).toFixed(6)), warningAtPct: PEG_WARNING_PCT, blockAtPct: PEG_BLOCK_PCT, source: 'Backfill pool token priceUsd; SaucerSwap pool snapshot' };
}
