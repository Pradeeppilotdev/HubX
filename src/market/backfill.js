import { getMarketNetwork, readCandles, readMarketPools, readPoolEvents } from './snapshot.js';

const HOUR = 3600;
const DAY = 24 * HOUR;
const BACKFILL_DAYS = 60;
const SEGMENT_DAYS = 7;
const MAX_SEGMENT_PAGES = 250;

// Look up anchors by HTS ID rather than a token symbol that anyone can reuse.
const ANCHOR_CONFIG = {
  mainnet: {
    wrappedHbar: '0.0.1456986',
    hbarRepresentations: ['0.0.0', '0.0.1062664', '0.0.1456986'],
    usdc: '0.0.456858',
    secondary: ['0.0.731861', '0.0.1460200', '0.0.834116', '0.0.3716059', '0.0.9770617', '0.0.10082597'],
  },
  testnet: {
    wrappedHbar: '0.0.15058',
    hbarRepresentations: ['0.0.0', '0.0.2230359', '0.0.15058'],
    usdc: '0.0.429274',
    secondary: ['0.0.1183558', '0.0.1418651'],
  },
};

function getAnchors(network) {
  const { wrappedHbar, hbarRepresentations, usdc, secondary } = ANCHOR_CONFIG[network];
  return new Map([
    ...hbarRepresentations.map((id) => [id, { tier: 1, priceTokenId: wrappedHbar }]),
    [usdc, { tier: 1, priceTokenId: usdc }],
    ...secondary.map((id) => [id, { tier: 2, priceTokenId: id }]),
  ]);
}

async function readHourlyCloses(tokenIds, api, from, to, fetchImpl) {
  const pairs = await Promise.all(tokenIds.map(async (id) => {
    const candles = await readCandles(id, api, from, to, 'HOUR', fetchImpl);
    const closes = new Map();
    for (const candle of candles) {
      const price = Number(candle.closeUsd);
      if (Number.isFinite(price) && price > 0) closes.set(candle.timestampSeconds, price);
    }
    return [id, closes];
  }));
  return new Map(pairs);
}

function priceSwap(pool, swap, anchors, prices, time) {
  if (!swap.soldTokenId || !swap.boughtTokenId) {
    return { volumeUsd: null, pricingStatus: 'ambiguous_swap' };
  }

  const sides = [
    { token: pool.tokenA, delta: swap.deltaA },
    { token: pool.tokenB, delta: swap.deltaB },
  ];
  const anchored = sides.filter(({ token }) => anchors.has(token.id));
  if (!anchored.length) return { volumeUsd: null, pricingStatus: 'no_supported_anchor' };

  const candleEnd = Math.floor(time / HOUR) * HOUR;
  const valuations = [];
  for (const { token, delta } of anchored) {
    const { tier, priceTokenId } = anchors.get(token.id);
    const priceUsd = prices.get(priceTokenId)?.get(candleEnd);
    if (priceUsd === undefined) continue;
    const valueUsd = Math.abs(Number(delta)) / 10 ** token.decimals * priceUsd;
    if (Number.isFinite(valueUsd)) valuations.push({ tokenId: token.id, priceTokenId, tier, priceUsd, valueUsd });
  }
  if (!valuations.length) return { volumeUsd: null, pricingStatus: 'missing_hourly_close' };

  const bestTier = Math.min(...valuations.map(({ tier }) => tier));
  const priceBasis = valuations.filter(({ tier }) => tier === bestTier);
  const volumeUsd = priceBasis.reduce((sum, { valueUsd }) => sum + valueUsd, 0) / priceBasis.length;
  return { volumeUsd, pricingStatus: 'priced', candleEndUnixSeconds: candleEnd, priceBasis };
}

function summarize(days) {
  const totals = { swaps: 0, pricedSwaps: 0, unpricedSwaps: 0, volumeUsd: 0 };
  for (const day of days) {
    totals.swaps += day.swaps;
    totals.pricedSwaps += day.pricedSwaps;
    totals.unpricedSwaps += day.unpricedSwaps;
    totals.volumeUsd += day.volumeUsd ?? 0;
  }
  if (totals.swaps && !totals.pricedSwaps) totals.volumeUsd = null;
  return totals;
}

function makeReport(histories, days, to) {
  return {
    fromUnixSeconds: to - days * DAY,
    toUnixSecondsExclusive: to,
    pools: histories.map(({ contractId, daily }) => ({ contractId, ...summarize(daily.slice(-days)) })),
  };
}

async function readLogSlice(pool, mirror, from, to, request) {
  const result = await readPoolEvents(pool, mirror, from, to, MAX_SEGMENT_PAGES, request);
  if (result.eventWindowComplete) {
    return { events: result.events, eventPages: result.eventPages };
  }
  if (to - from <= HOUR) {
    throw new Error(`Incomplete Mirror Node history for ${pool.contractId} from ${from} to ${to}`);
  }
  const middle = Math.floor((from + to) / 2);
  const first = await readLogSlice(pool, mirror, from, middle, request);
  const second = await readLogSlice(pool, mirror, middle, to, request);
  return {
    events: [...first.events, ...second.events],
    eventPages: first.eventPages + second.eventPages,
  };
}

async function readSegment(pool, { network, mirror, from, to, selectedPools, request, checkpoint, onPoolDay }) {
  if (!selectedPools) return { ...pool, ...await readLogSlice(pool, mirror, from, to, request) };

  async function readDay(start) {
    const end = Math.min(start + DAY, to);
    const readSlice = () => readLogSlice(pool, mirror, start, end, request);
    const slice = checkpoint
      ? await checkpoint({ network, pool, from: start, to: end }, readSlice)
      : await readSlice();
    onPoolDay?.({
      contractId: pool.contractId,
      fromUnixSeconds: start,
      eventCount: slice.events.length,
      eventPages: slice.eventPages,
      cached: slice.cached ?? false,
    });
    return slice;
  }

  const days = [];
  // Two days per pool keeps independent windows moving while preserving event order.
  for (let start = from; start < to; start += 2 * DAY) {
    const starts = [start, start + DAY].filter((day) => day < to);
    days.push(...await Promise.all(starts.map(readDay)));
  }
  return {
    ...pool,
    events: days.flatMap(({ events }) => events),
    eventPages: days.reduce((sum, day) => sum + day.eventPages, 0),
  };
}

/** Collect one 60-day history ending at a UTC midnight and report both trailing windows. */
export async function readMarketBackfill({
  network = 'mainnet',
  tokenIds,
  selectedPools,
  endUnixSeconds = Math.floor(Date.now() / 1000 / DAY) * DAY,
  fetchImpl = fetch,
  onSegment,
  onPoolDay,
  checkpoint,
} = {}) {
  if (!Number.isSafeInteger(endUnixSeconds) || endUnixSeconds % DAY !== 0 || endUnixSeconds < BACKFILL_DAYS * DAY
    || endUnixSeconds > Math.floor(Date.now() / 1000)) {
    throw new Error('Backfill end must be a UTC midnight at or before today, with 60 prior days');
  }

  const config = getMarketNetwork(network);
  const { tokens, pools } = selectedPools
    ? { tokens: [], pools: selectedPools }
    : await readMarketPools(network, tokenIds, fetchImpl);
  const anchors = getAnchors(network);
  const poolTokenIds = pools.flatMap(({ tokenA, tokenB }) => [tokenA.id, tokenB.id]);
  const priceTokenIds = [...new Set(poolTokenIds.filter((id) => anchors.has(id)).map((id) => anchors.get(id).priceTokenId))];
  const from = endUnixSeconds - BACKFILL_DAYS * DAY;
  const histories = pools.map((pool) => ({
    ...pool,
    eventPages: 0,
    daily: Array.from({ length: BACKFILL_DAYS }, (_, day) => ({
      fromUnixSeconds: from + day * DAY,
      swaps: 0,
      pricedSwaps: 0,
      unpricedSwaps: 0,
      volumeUsd: 0,
    })),
    events: [],
  }));

  for (let start = from; start < endUnixSeconds; start += SEGMENT_DAYS * DAY) {
    const end = Math.min(start + SEGMENT_DAYS * DAY, endUnixSeconds);
    const [prices, segments] = await Promise.all([
      readHourlyCloses(priceTokenIds, config.saucerSwap, start - HOUR, end, fetchImpl),
      Promise.all(pools.map((pool) => readSegment(pool, {
        network, mirror: config.mirror, from: start, to: end, selectedPools, request: fetchImpl, checkpoint, onPoolDay,
      }))),
    ]);
    for (const [index, segment] of segments.entries()) {
      const history = histories[index];
      history.eventPages += segment.eventPages;
      for (const event of segment.events) {
        const time = Number(event.timestamp.split('.')[0]);
        if (!Number.isSafeInteger(time) || time < start || time >= end) {
          throw new Error(`Unexpected event timestamp ${event.timestamp} for pool ${segment.contractId}`);
        }
        if (event.type !== 'swap') {
          history.events.push(event);
          continue;
        }
        const { notionalUsdAtSnapshotPrice, ...rawSwap } = event;
        const valuation = priceSwap(segment, rawSwap, anchors, prices, time);
        history.events.push({ ...rawSwap, ...valuation });
        const day = history.daily[Math.floor((time - from) / DAY)];
        day.swaps++;
        if (valuation.volumeUsd === null) {
          day.unpricedSwaps++;
        } else {
          day.pricedSwaps++;
          day.volumeUsd += valuation.volumeUsd;
        }
      }
    }
    onSegment?.({ fromUnixSeconds: start, toUnixSecondsExclusive: end });
  }

  for (const { daily } of histories) {
    for (const day of daily) {
      if (day.swaps && !day.pricedSwaps) day.volumeUsd = null;
    }
  }
  return {
    network,
    priceMethod: 'historical_hourly_close_anchor_tiers',
    tokens,
    pools: histories,
    reports: {
      last60Days: makeReport(histories, BACKFILL_DAYS, endUnixSeconds),
      last30Days: makeReport(histories, 30, endUnixSeconds),
    },
  };
}
