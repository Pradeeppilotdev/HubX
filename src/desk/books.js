import { PAYMENT_ASSET } from './offer.js';

/**
 * Aggregate HubX HCS ledger events into readable books.
 * Amounts stay separated by asset: USDC atomic units are never netted
 * against HBAR fees without an explicit conversion basis.
 */
export function aggregateBooks(events) {
  const books = {
    calls: 0,
    feeInUsdcAtomic: 0n,
    costOutUsdcAtomic: 0n,
    tradesExecuted: 0,
    tradesRejected: 0,
    events: 0,
  };
  for (const event of events ?? []) {
    if (!event || typeof event !== 'object') continue;
    books.events++;
    const details = event.details ?? {};
    if (event.type === 'call') books.calls++;
    else if (event.type === 'fee_in' && details.asset === PAYMENT_ASSET) books.feeInUsdcAtomic += BigInt(details.amountAtomic ?? 0);
    else if (event.type === 'cost_out' && details.asset === PAYMENT_ASSET) books.costOutUsdcAtomic += BigInt(details.amountAtomic ?? 0);
    else if (event.type === 'trade') {
      if (details.status === 'EXECUTED') books.tradesExecuted++;
      else if (details.status === 'REJECTED') books.tradesRejected++;
    }
  }
  return {
    ...books,
    feeInUsdcAtomic: books.feeInUsdcAtomic.toString(),
    costOutUsdcAtomic: books.costOutUsdcAtomic.toString(),
    netUsdcAtomic: (books.feeInUsdcAtomic - books.costOutUsdcAtomic).toString(),
  };
}
