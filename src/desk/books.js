import { PAYMENT_ASSET } from './offer.js';

/**
 * Aggregate HubX HCS ledger events into readable books.
 * Amounts stay separated by asset: USDC atomic units are never netted
 * against HBAR fees without an explicit conversion basis.
 */
/** Daily books for the Most Profitable proof panel: fee_in vs cost_out per UTC day. */
export function aggregateDaily(events) {
  const days = {};
  for (const event of events ?? []) {
    if (!event?.ts || !Number.isFinite(Date.parse(event.ts))) continue;
    const day = new Date(event.ts).toISOString().slice(0, 10);
    const bucket = days[day] ??= { day, feeInUsdcAtomic: '0', costOutUsdcAtomic: '0', netUsdcAtomic: '0', costOutTinybar: '0', calls: 0, tradesExecuted: 0, tradesRejected: 0 };
    const details = event.details ?? {};
    if (event.type === 'call') bucket.calls++;
    else if (event.type === 'fee_in' && details.asset === PAYMENT_ASSET) bucket.feeInUsdcAtomic = (BigInt(bucket.feeInUsdcAtomic) + BigInt(details.amountAtomic ?? 0)).toString();
    else if (event.type === 'cost_out' && details.asset === PAYMENT_ASSET) bucket.costOutUsdcAtomic = (BigInt(bucket.costOutUsdcAtomic) + BigInt(details.amountAtomic ?? 0)).toString();
    else if (event.type === 'cost_out' && details.asset === '0.0.0') bucket.costOutTinybar = (BigInt(bucket.costOutTinybar) + BigInt(details.amountAtomic ?? 0)).toString();
    else if (event.type === 'trade' && details.status === 'EXECUTED') bucket.tradesExecuted++;
    else if (event.type === 'trade' && details.status === 'REJECTED') bucket.tradesRejected++;
  }
  for (const bucket of Object.values(days)) {
    bucket.netUsdcAtomic = (BigInt(bucket.feeInUsdcAtomic) - BigInt(bucket.costOutUsdcAtomic)).toString();
  }
  return Object.values(days).sort((a, b) => a.day.localeCompare(b.day));
}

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
