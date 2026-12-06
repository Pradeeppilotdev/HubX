const status = document.getElementById('status');
const list = document.getElementById('pool-list');
const copy = document.getElementById('copy');
const copyStatus = document.getElementById('copy-status');
const labels = { TOP_PICK: 'Top pick', SUPPLY: 'Supply', WAIT: 'Wait', AVOID: 'Avoid' };
const apr = new Intl.NumberFormat('en-US', { style: 'percent', maximumFractionDigits: 2, minimumFractionDigits: 2 });
const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 });
const shortUsd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', notation: 'compact', maximumFractionDigits: 2 });
const date = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric' });
const time = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const text = (id, value) => { document.getElementById(id).textContent = value; };
const byId = (id) => document.getElementById(id);
let fullRequest;
let currentPools = [];
let currentOffer = null;
let topPoolGlobal = null;
let poolFilter = 'all';
let poolQuery = '';
let currentProfile = 'balanced';
let currentSizeScale = 1;
let ledgerTopicId = null;
let currentLedger = null;

let storedTheme = null;
try { storedTheme = localStorage.getItem('hubx-theme'); } catch { storedTheme = null; }
if (storedTheme === 'dark' || storedTheme === 'light') document.documentElement.dataset.theme = storedTheme;
const themeToggle = byId('theme-toggle');
if (themeToggle) {
  themeToggle.checked = document.querySelector(':root') && document.documentElement.dataset.theme
    ? document.documentElement.dataset.theme === 'dark'
    : typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches;
  const syncThemeLabel = () => { const el = byId('theme-label'); if (el) el.textContent = themeToggle.checked ? 'Dark' : 'Light'; };
  syncThemeLabel();
  themeToggle.addEventListener('change', () => {
    const mode = themeToggle.checked ? 'dark' : 'light';
    document.documentElement.dataset.theme = mode;
    try { localStorage.setItem('hubx-theme', mode); } catch { /* private mode */ }
    syncThemeLabel();
  });
}

function showBadge(element, verdict) {
  element.dataset.label = verdict;
  element.textContent = labels[verdict];
}

function showApr(id, value) {
  const element = document.getElementById(id);
  element.dataset.negative = Number.isFinite(value) && value < 0;
  element.textContent = Number.isFinite(value) ? apr.format(value / 100) : '—';
}

function showPool(pool, offer) {
  for (const button of list.querySelectorAll('button')) {
    button.setAttribute('aria-pressed', String(button.dataset.pool === pool.poolId));
  }
  text('pool-id', `${pool.poolId} · ${String(pool.version ?? '').toUpperCase()}`);
  text('pool-title', pool.pair);
  showBadge(document.getElementById('verdict-label'), pool.verdict);
  text('reason', pool.reason);
  showApr('apr-30', pool.apr30);
  showApr('apr-60', pool.apr60);
  text('liquidity', Number.isFinite(pool.liquidityUsd) ? shortUsd.format(pool.liquidityUsd) : '—');
  document.getElementById('liquidity').title = Number.isFinite(pool.liquidityUsd) ? usd.format(pool.liquidityUsd) : '';
  text('window-end', Number.isFinite(Date.parse(pool.windowEnd)) ? `${date.format(new Date(pool.windowEnd))} UTC` : '—');
  text('scored-at', `${time.format(new Date(pool.scoredAt))} UTC`);
  const target = new URL(offer.path, window.location.origin);
  target.searchParams.set('asset', pool.poolId);
  const agentAction = {
    TOP_PICK: 'May supply on testnet after purchase — guardrails can only tighten',
    SUPPLY: 'May supply on testnet after purchase',
    WAIT: 'No trade — the agent refuses WAIT verdicts',
    AVOID: 'Blocked — AVOID is never executed',
  };
  text('agent-action-outcome', agentAction[pool.verdict] || '—');
  text('agent-action-profile', `${currentProfile} · size ×${currentSizeScale}`);
  text('command', `GET ${target.pathname}${target.search}`);
  fullRequest = `curl -i '${target.href}'`;
  copy.textContent = 'Copy request';
  copyStatus.textContent = '';
}

function makePoolButton(pool, offer) {
  const button = document.createElement('button');
  button.type = 'button';
  button.dataset.pool = pool.poolId;
  button.setAttribute('aria-pressed', 'false');
  const identity = document.createElement('span');
  const pair = document.createElement('span');
  pair.className = 'pool-name';
  pair.textContent = pool.pair;
  const version = document.createElement('span');
  version.className = 'pool-version';
  version.textContent = String(pool.version ?? '').toUpperCase();
  identity.append(pair, version, makeRowReason(pool.reason));
  const badge = document.createElement('span');
  badge.className = 'verdict-badge';
  showBadge(badge, pool.verdict);
  button.append(identity, badge);
  button.addEventListener('click', () => showPool(pool, offer));
  return button;
}

const VERDICT_ORDER = ['TOP_PICK', 'SUPPLY', 'WAIT', 'AVOID'];
const VERDICT_LABELS = { TOP_PICK: 'Top pick', SUPPLY: 'Supply', WAIT: 'Wait', AVOID: 'Avoid' };

function renderDistribution(pools) {
  const counts = new Map();
  for (const pool of pools) counts.set(pool.verdict, (counts.get(pool.verdict) || 0) + 1);
  const keys = [...VERDICT_ORDER.filter((v) => counts.has(v)), ...[...counts.keys()].filter((v) => !VERDICT_ORDER.includes(v))];
  text('dist-title', `All ${pools.length} pools`);
  byId('dist-legend').replaceChildren(...keys.map((v) => {
    const span = document.createElement('span');
    const dot = document.createElement('i');
    dot.className = 'dist-dot';
    dot.dataset.label = VERDICT_ORDER.includes(v) ? v : 'OTHER';
    dot.setAttribute('aria-hidden', 'true');
    span.append(dot, document.createTextNode(`${counts.get(v)} ${(VERDICT_LABELS[v] || v).toLowerCase()}`));
    return span;
  }));
  byId('dist-bar').replaceChildren(...keys.map((v) => {
    const seg = document.createElement('span');
    seg.dataset.label = VERDICT_ORDER.includes(v) ? v : 'OTHER';
    seg.style.flexGrow = String(counts.get(v));
    return seg;
  }));
}

function renderBestCard() {
  const top = currentPools.find((pool) => pool.verdict === 'TOP_PICK') || currentPools[0];
  if (!top) return;
  topPoolGlobal = top;
  const badge = byId('best-badge');
  badge.dataset.label = top.verdict;
  badge.textContent = labels[top.verdict] || top.verdict;
  text('best-name', `${top.pair}${top.version ? ` ${String(top.version).toUpperCase()}` : ''}`);
  text('best-apr', top.apr30 != null ? `${top.apr30.toFixed(2)}%` : '—');
  byId('best-card').hidden = false;
}

function renderPoolList() {
  const filtered = currentPools.filter((pool) => (poolFilter === 'all' || pool.verdict === poolFilter)
    && `${pool.pair} ${pool.version ?? ''} ${pool.poolId}`.toLowerCase().includes(poolQuery));
  const groups = [...VERDICT_ORDER.filter((v) => filtered.some((pool) => pool.verdict === v)),
    ...new Set(filtered.map((pool) => pool.verdict).filter((v) => !VERDICT_ORDER.includes(v)))];
  const nodes = [];
  for (const verdict of groups) {
    const heading = document.createElement('p');
    heading.className = 'grp-label';
    heading.textContent = labels[verdict] || verdict;
    nodes.push(heading);
    for (const pool of filtered.filter((entry) => entry.verdict === verdict)) nodes.push(makePoolButton(pool, currentOffer));
  }
  if (!nodes.length) {
    const empty = document.createElement('p');
    empty.className = 'grp-label';
    empty.textContent = 'No pools match';
    nodes.push(empty);
  }
  byId('pool-list').replaceChildren(...nodes);
  text('pool-count', `${filtered.length}/${currentPools.length}`);
}

copy.addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(fullRequest);
    copy.textContent = 'Copied';
    copyStatus.textContent = 'Request copied to clipboard';
  } catch {
    const selection = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(document.getElementById('command'));
    selection.removeAllRanges();
    selection.addRange(range);
    copyStatus.textContent = 'Copy the selected request';
  }
});

byId('best-card').addEventListener('click', () => {
  if (!topPoolGlobal || !currentOffer) return;
  showPool(topPoolGlobal, currentOffer);
  byId('desk').scrollIntoView({ behavior: 'smooth', block: 'start' });
});

byId('pool-search').addEventListener('input', (event) => {
  poolQuery = event.target.value.trim().toLowerCase();
  renderPoolList();
});

for (const button of document.querySelectorAll('[data-pool-filter]')) {
  button.addEventListener('click', () => {
    poolFilter = button.dataset.poolFilter;
    for (const candidate of document.querySelectorAll('[data-pool-filter]')) {
      candidate.setAttribute('aria-pressed', String(candidate === button));
    }
    renderPoolList();
  });
}

function ledgerPresent(event) {
  const details = event.details ?? {};
  const kind = details.kind ?? '';
  let title = 'Ledger event';
  let badge = 'Event';
  let badgeLabel = 'WAIT';
  if (event.type === 'fee_in') {
    title = kind === 'ask_sale' ? 'Ask answered' : kind === 'lane_sale' ? 'Lane verdict sold' : kind === 'market_brief_sale' ? 'Market brief sold' : 'Verdict sold';
    badge = 'Fee in';
    badgeLabel = 'SUPPLY';
  } else if (event.type === 'cost_out') {
    title = kind === 'inference_purchase' ? 'Inference purchased'
      : kind === 'verdict_purchase' ? 'Verdict purchased'
      : kind === 'price_feed_purchase' ? 'Price feed purchased'
      : (kind ? kind.replaceAll('_', ' ').replace(/\b\w/g, (c) => c.toUpperCase()) : 'Purchase');
    badge = 'Cost out';
    badgeLabel = 'WAIT';
  } else if (event.type === 'call') {
    title = details.verdict ? `Verdict called · ${details.verdict}` : 'Verdict called';
    badge = 'Call';
    badgeLabel = details.verdict || 'WAIT';
  } else if (event.type === 'trade') {
    title = details.status === 'EXECUTED' ? 'Trade executed' : 'Trade rejected';
    badge = details.status === 'EXECUTED' ? 'Executed' : 'Rejected';
    badgeLabel = details.status === 'EXECUTED' ? 'TOP_PICK' : 'AVOID';
  }
  const typeWord = event.type === 'fee_in' ? 'earned' : event.type === 'cost_out' ? 'spent'
    : event.type === 'trade' ? String(details.status ?? 'trade').toLowerCase()
    : event.type === 'call' ? 'called' : event.type;
  const sub = [typeWord, kind ? kind.replaceAll('_', ' ') : '', details.poolId].filter(Boolean).join(' · ');
  return { title, badge, badgeLabel, sub };
}

function makeLedgerItem(event) {
  const { title, badge, badgeLabel, sub } = ledgerPresent(event);
  const item = document.createElement('li');
  item.className = 'feed-item';
  const seq = document.createElement('span');
  seq.className = 'feed-seq';
  seq.textContent = `#${event.sequence}`;
  const main = document.createElement('span');
  main.className = 'feed-main';
  const strong = document.createElement('b');
  strong.textContent = title;
  const subEl = document.createElement('span');
  subEl.className = 'feed-sub';
  subEl.textContent = sub;
  main.append(strong, subEl);
  const badgeEl = document.createElement('span');
  badgeEl.className = 'verdict-badge';
  badgeEl.dataset.label = badgeLabel;
  badgeEl.textContent = badge;
  item.append(seq, main, badgeEl);
  return item;
}

function renderDailyChart(events, asset) {
  const byDay = new Map();
  let totalFee = 0n;
  let totalCost = 0n;
  for (const event of events) {
    const details = event.details ?? {};
    if (event.type !== 'fee_in' && event.type !== 'cost_out') continue;
    if (details.asset && asset && details.asset !== asset) continue;
    const seconds = Number(String(event.consensus_timestamp ?? '').split('.')[0]);
    if (!Number.isFinite(seconds) || !seconds) continue;
    const day = new Date(seconds * 1000).toISOString().slice(0, 10);
    const row = byDay.get(day) || { fee: 0n, cost: 0n };
    const amount = BigInt(details.amountAtomic ?? 0);
    if (event.type === 'fee_in') { row.fee += amount; totalFee += amount; }
    else { row.cost += amount; totalCost += amount; }
    byDay.set(day, row);
  }
  const chart = byId('books-chart');
  const caption = byId('books-chart-caption');
  const activeDays = byDay.size;
  const today = new Date();
  today.setUTCHours(0, 0, 0, 0);
  const days = [];
  for (let i = 6; i >= 0; i--) {
    const iso = new Date(today.getTime() - i * 86400000).toISOString().slice(0, 10);
    days.push([iso, byDay.get(iso) || { fee: 0n, cost: 0n }]);
  }
  if (!activeDays) {
    chart.replaceChildren();
    chart.textContent = 'No daily ledger entries yet.';
    if (caption) caption.textContent = '—';
    return;
  }
  let max = 1;
  for (const [, row] of days) max = Math.max(max, Number(row.fee), Number(row.cost));
  const usdc = (atomic) => `${(Number(atomic) / 1e6).toFixed(2)} USDC`;
  const fmtDay = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' });
  const bar = (amount, cls, label) => {
    const el = document.createElement('div');
    el.className = `chart-bar ${cls}`;
    el.style.height = amount === 0n ? '0%' : `${Math.max(6, Math.round((Number(amount) / max) * 100))}%`;
    el.title = `${label}: ${usdc(amount)}`;
    return el;
  };
  chart.replaceChildren(...days.map(([day, row]) => {
    const col = document.createElement('div');
    col.className = 'chart-day';
    const bars = document.createElement('div');
    bars.className = 'chart-bars';
    bars.append(bar(row.fee, 'fee', 'fee_in'), bar(row.cost, 'cost', 'cost_out'));
    const label = document.createElement('span');
    label.className = 'chart-label';
    label.textContent = fmtDay(day);
    col.append(bars, label);
    return col;
  }));
  if (caption) caption.textContent = `${activeDays} active day${activeDays === 1 ? '' : 's'} · earned ${usdc(totalFee)} · spent ${usdc(totalCost)}`;
  text('books-chart-range', `${fmtDay(days[0][0])} – ${fmtDay(days.at(-1)[0])} UTC`);
}

async function loadBooks(ledger) {
  if (!ledger?.topicId) return;
  const topicLink = document.getElementById('books-topic');
  ledgerTopicId = ledger.topicId;
  topicLink.href = `https://hashscan.io/testnet/topic/${encodeURIComponent(ledger.topicId)}`;
  try {
    const messages = [];
    let nextUrl = `https://testnet.mirrornode.hedera.com/api/v1/topics/${encodeURIComponent(ledger.topicId)}/messages?limit=100&order=desc`;
    for (let page = 0; page < 4 && nextUrl; page++) {
      const response = await fetch(nextUrl);
      if (!response.ok) throw new Error();
      const body = await response.json();
      messages.push(...(body.messages ?? []));
      const next = body.links?.next;
      nextUrl = next ? new URL(next, 'https://testnet.mirrornode.hedera.com/api/v1').href : null;
    }
    const events = (messages ?? []).map((message) => {
      try {
        const bytes = Uint8Array.from(atob(message.message), (c) => c.charCodeAt(0));
        return { sequence: message.sequence_number, consensus_timestamp: message.consensus_timestamp, ...JSON.parse(new TextDecoder().decode(bytes)) };
      } catch {
        return null;
      }
    }).filter(Boolean);
    let calls = 0; let feeIn = 0n; let costOut = 0n; let executed = 0; let rejected = 0;
    for (const event of events) {
      const details = event.details ?? {};
      if (event.type === 'call') calls++;
      else if (event.type === 'fee_in' && details.asset === ledger.asset) feeIn += BigInt(details.amountAtomic ?? 0);
      else if (event.type === 'cost_out' && details.asset === ledger.asset) costOut += BigInt(details.amountAtomic ?? 0);
      else if (event.type === 'trade' && details.status === 'EXECUTED') executed++;
      else if (event.type === 'trade' && details.status === 'REJECTED') rejected++;
    }
    const usdc = (atomic) => `${(Number(atomic) / 1e6).toFixed(2)} USDC`;
    text('books-calls', String(calls));
    text('books-feein', usdc(feeIn));
    text('books-executed', String(executed));
    text('books-net', usdc(feeIn - costOut));
    text('books-trades', `Trader-agent trades: ${executed} executed · ${rejected} rejected by guardrails · ${events.length} ledger events read live from HCS.`);
    text('kpi-calls-value', String(calls));
    text('kpi-calls-sub', `${usdc(feeIn)} earned in fees`);
    text('kpi-ledger-value', String(events.length));
    text('kpi-ledger-sub', 'events read live from HCS');
    text('kpi-blocked-value', String(rejected));
    text('kpi-blocked-sub', 'refused by guardrails');
    const list = document.getElementById('books-list');
    list.replaceChildren(...events.slice(0, 6).map(makeLedgerItem));
    renderDailyChart(events, ledger.asset);
  } catch {
    text('books-trades', 'Ledger books are unavailable right now; the HCS topic link above has the raw record.');
    const caption = byId('books-chart-caption');
    if (caption) caption.textContent = 'Unavailable right now';
  }
}

try {
  const response = await fetch('/v1/pools');
  if (!response.ok) throw new Error();
  const { pools, offer, ledger, profile: initialProfile, sizeScale: initialSizeScale } = await response.json();
  currentLedger = ledger;
  if (initialProfile) currentProfile = initialProfile;
  if (initialSizeScale != null) currentSizeScale = initialSizeScale;
  loadBooks(ledger);
  if (!pools.length) {
    status.textContent = 'No pool verdicts are available in this snapshot.';
  } else {
    const price = Number(offer.amountAtomic) / 1e6;
    text('offer-price', `${price.toFixed(2)} testnet USDC`);
    currentPools = pools;
    currentOffer = offer;
    renderPoolList();
    renderDistribution(pools);
    renderBestCard();
    showPool(pools[0], offer);
    const verdictCounts = pools.reduce((counts, pool) => ({ ...counts, [pool.verdict]: (counts[pool.verdict] || 0) + 1 }), {});
    text('kpi-routes-value', String(pools.length));
    text('kpi-routes-sub', `${verdictCounts.TOP_PICK || 0} top pick · ${verdictCounts.SUPPLY || 0} supply · ${verdictCounts.WAIT || 0} wait · ${verdictCounts.AVOID || 0} avoid`);
    document.getElementById('desk').hidden = false;
    document.getElementById('snapshot').hidden = false;
    status.hidden = true;
  }
} catch {
  status.textContent = 'Saved verdicts are unavailable. Reload to try again.';
}


// ---- Lane screens: list-left / detail-right per lane, live-updated ----
const LANES = {
  eth: { title: 'ETH tokens', sub: 'Ethereum tokens scored from Uniswap pool momentum — free summary here, paid full lane via API.', url: '/v1/eth/verdicts', period: 120, qualifies: ['HOT', 'HOT_STRETCHED'] },
  meme: { title: 'Native memes', sub: 'Hedera-native memecoins — trust checks, liquidity and price-shape readings.', url: '/v1/meme/verdicts', period: 120, qualifies: ['TOP_PICK', 'SUPPLY', 'HOT', 'HOT_STRETCHED'] },
  price: { title: 'PriceLine', sub: 'Price-line entries and exits for perps (Hyperliquid) from the price lane.', url: '/v1/price/verdicts', period: 900, qualifies: ['BUY_ZONE', 'SHORT_ZONE'] },
  oracle: { title: 'Oracle · live price checks', sub: 'Live HBAR/USD reference prices vs SaucerSwap pools — divergence WARN/BLOCK gates every trade.', url: '/v1/oracle', period: 900, qualifies: ['OK', 'TIGHT', 'NONE'] },
};
const laneState = { screen: 'routes', risk: 'balanced', cache: {}, selected: {}, fetchedAt: {}, query: '' };

function shortAsset(asset) {
  const value = String(asset ?? '—');
  return /^0x[0-9a-fA-F]{40}$/.test(value) ? `${value.slice(0, 6)}…${value.slice(-4)}` : value;
}

function formatAction(action) {
  if (action == null) return '—';
  if (typeof action === 'string') return action.slice(0, 80);
  return String(action.line || action.instruction || action.type || action.action || '—').slice(0, 80);
}

function venueUrlFor(lane, raw) {
  if (lane === 'eth') {
    return /^0x[0-9a-fA-F]{40}$/.test(raw.asset || '')
      ? `https://app.uniswap.org/swap?chain=ethereum&inputCurrency=ETH&outputCurrency=${raw.asset}` : null;
  }
  if (lane === 'price') return `https://app.hyperliquid.xyz/trade/${encodeURIComponent(raw.asset || raw.coin || '')}`;
  if (lane === 'oracle') return raw.pool_id ? `https://hashscan.io/mainnet/contract/${raw.pool_id}` : null;
  if (lane === 'meme') {
    const poolId = raw.readings?.pool?.pool || raw.readings?.pool_id;
    if (poolId) return `https://www.saucerswap.finance/pool/${poolId}`;
    return /^0\.0\.\d+$/.test(raw.asset || '') ? `https://hashscan.io/mainnet/token/${raw.asset}` : null;
  }
  return null;
}

function statsFor(lane, raw) {
  const readings = raw.readings || {};
  if (lane === 'eth') {
    return [
      ['Price USD', readings.price_usd != null ? `$${Number(readings.price_usd).toLocaleString('en-US', { maximumFractionDigits: 6 })}` : null],
      ['Venue', readings.pool?.venue ?? null],
      ['Quote', readings.pool?.quote ?? null],
      ['Pool', readings.pool?.pool ? shortAsset(readings.pool.pool) : null],
    ].filter(([, value]) => value != null && value !== '');
  }
  if (lane === 'oracle') {
    return [
      ['Divergence', raw.divergence_pct == null ? null : `${raw.divergence_pct}%`],
      ['Flag', raw.flag || null],
      ['Pool', raw.pool_id ? shortAsset(raw.pool_id) : null],
    ].filter(([, value]) => value != null && value !== '');
  }
  if (lane === 'price') {
    const action = raw.action || {};
    return [
      ['Instruction', action.instruction || null],
      ['Entry', action.entry_price ?? action.entry ?? null],
      ['Stop', action.stop_price ?? action.stop ?? null],
      ['Leverage', action.leverage ?? null],
    ].filter(([, value]) => value != null && value !== '');
  }
  const picks = [['Price USD', readings.priceUsd ?? readings.price_usd], ['Market cap', readings.marketCapUsd ?? readings.mcapUsd], ['Liquidity', readings.liquidityUsd], ['Trust', readings.trust?.verdict || readings.trust?.status]];
  return picks.filter(([, value]) => value != null && value !== '');
}

function normalizeRows(lane, data) {
  if (lane === 'oracle') {
    return (Array.isArray(data?.pools) ? data.pools : []).map((pool) => ({
      key: pool.pool_id || pool.pair,
      asset: pool.pair || pool.pool_id || '—',
      label: pool.flag || '—',
      reason: pool.reason || '—',
      action: pool.divergence_pct == null ? '—' : `${pool.divergence_pct}% divergence`,
      raw: pool,
    }));
  }
  const items = Array.isArray(data) ? data : (data?.verdicts ?? []);
  return items.map((verdict) => {
    const parts = splitReason(verdict.reason);
    return {
      key: verdict.id || verdict.asset,
      asset: verdict.readings?.symbol || parts.ticker || shortAsset(verdict.asset || verdict.id),
      address: /^0x[0-9a-fA-F]{40}$/.test(verdict.asset || '') ? verdict.asset : '',
      label: verdict.label || '—',
      reason: parts.short || '—',
      trust: parts.trust,
      action: formatAction(verdict.action),
      raw: verdict,
    };
  });
}

// Lane reasons arrive as "TICKER: text | trust: … | boilerplate". Keep the first part, pull out ticker and trust.
function splitReason(reason) {
  const segments = String(reason ?? '').split(' | ').map((s) => s.trim()).filter(Boolean);
  let first = segments[0] || '';
  let ticker = '';
  const match = first.match(/^([A-Za-z0-9$.\-]{1,15}):\s+(.+)$/s);
  if (match && match[1].toLowerCase() !== 'trust') { ticker = match[1]; first = match[2]; }
  const trustSeg = segments.find((s) => /^trust:/i.test(s));
  const trust = trustSeg ? (trustSeg.replace(/^trust:\s*/i, '').match(/^[A-Z_]+/) || [''])[0] : '';
  return { ticker, short: first, trust };
}

function makeRowReason(reasonText) {
  const el = document.createElement('span');
  el.className = 'row-reason';
  el.textContent = reasonText || '';
  el.title = reasonText || '';
  return el;
}

const laneInflight = {};
async function fetchLaneRows(lane) {
  const risk = laneState.risk;
  const flightKey = `${lane}:${risk}`;
  if (!laneInflight[flightKey]) {
    laneInflight[flightKey] = (async () => {
      const view = lane === 'eth' || lane === 'price' ? '&view=summary' : '';
      const response = await fetch(`${LANES[lane].url}?risk=${risk}${view}`);
      if (!response.ok) throw new Error(String(response.status));
      const data = await response.json();
      const entry = { data, rows: normalizeRows(lane, data) };
      if (laneState.risk === risk) { laneState.cache[lane] = entry; laneState.fetchedAt[lane] = Date.now(); }
      return entry;
    })().finally(() => { delete laneInflight[flightKey]; });
  }
  return laneInflight[flightKey];
}

function renderLaneList(lane, changedKeys = new Set()) {
  const { rows } = laneState.cache[lane];
  const query = laneState.query;
  const visible = rows.filter((row) => !query || `${row.asset} ${row.label} ${row.key} ${row.address || ''}`.toLowerCase().includes(query)).slice(0, 80);
  const nodes = [];
  let lastLabel = null;
  for (const row of visible) {
    if (row.label !== lastLabel) {
      const heading = document.createElement('p');
      heading.className = 'grp-label';
      heading.textContent = row.label;
      nodes.push(heading);
      lastLabel = row.label;
    }
    const button = document.createElement('button');
    button.type = 'button';
    button.className = changedKeys.has(row.key) ? 'lane-item pulse' : 'lane-item';
    button.dataset.key = row.key;
    button.setAttribute('aria-pressed', String(laneState.selected[lane] === row.key));
    const identity = document.createElement('span');
    identity.className = 'row-identity';
    const name = document.createElement('span');
    name.className = 'lane-item-asset';
    name.textContent = row.asset;
    if (row.address) name.title = row.address;
    identity.append(name, makeRowReason(row.reason));
    identity.lastChild.textContent = row.reason.split('; ')[0];
    const badge = document.createElement('span');
    badge.className = 'verdict-badge';
    badge.dataset.label = row.label;
    badge.textContent = row.label;
    button.append(identity, badge);
    button.addEventListener('click', () => selectLaneRow(lane, row.key));
    nodes.push(button);
  }
  if (!nodes.length) {
    const empty = document.createElement('p');
    empty.className = 'grp-label';
    empty.textContent = 'No verdicts match';
    nodes.push(empty);
  }
  byId('lane-list').replaceChildren(...nodes);
}

function renderLaneDetail(lane, row) {
  const el = byId('lane-detail');
  el.replaceChildren();
  const header = document.createElement('div');
  header.className = 'pool-header';
  const left = document.createElement('div');
  const code = document.createElement('p');
  code.className = 'code';
  code.textContent = row.address ? shortAsset(row.address) : shortAsset(row.raw.id || row.raw.pool_id || row.asset);
  if (row.address) code.title = row.address;
  const title = document.createElement('h2');
  title.textContent = row.asset;
  left.append(code, title);
  const badge = document.createElement('span');
  badge.className = 'verdict-badge';
  badge.dataset.label = row.label;
  badge.textContent = row.label;
  header.append(left, badge);
  const reason = document.createElement('p');
  reason.className = 'reason';
  reason.textContent = row.reason;
  el.append(header, reason);

  const stats = statsFor(lane, row.raw);
  if (row.trust && !stats.some(([label]) => label === 'Trust')) stats.push(['Trust', row.trust.charAt(0) + row.trust.slice(1).toLowerCase().replaceAll('_', ' ')]);
  if (stats.length) {
    const tiles = document.createElement('div');
    tiles.className = 'stat-tiles';
    for (const [label, value] of stats) {
      const tile = document.createElement('div');
      tile.className = 'stat-tile';
      const dt = document.createElement('span');
      dt.textContent = label;
      const dd = document.createElement('strong');
      dd.textContent = String(value);
      tile.append(dt, dd);
      tiles.append(tile);
    }
    el.append(tiles);
  }

  if (row.raw.action && typeof row.raw.action === 'object') {
    const pre = document.createElement('pre');
    pre.className = 'action-json';
    pre.textContent = JSON.stringify(row.raw.action, null, 2).slice(0, 900);
    el.append(pre);
  }

  const venue = venueUrlFor(lane, row.raw);
  if (venue) {
    const link = document.createElement('a');
    link.className = 'venue-link';
    link.href = venue;
    link.target = '_blank';
    link.rel = 'noopener';
    link.textContent = 'Open venue ↗';
    el.append(link);
  }

  const endpoint = lane === 'meme' ? '/v1/meme/full' : lane === 'price' ? '/v1/price/full' : LANES[lane].url;
  const snippet = document.createElement('div');
  snippet.className = 'command lane-snippet';
  const snippetCode = document.createElement('code');
  snippetCode.textContent = `GET ${endpoint}${lane === 'eth' || lane === 'oracle' ? ' (free summary)' : ' (paid x402)'}`;
  const copyBtn = document.createElement('button');
  copyBtn.type = 'button';
  copyBtn.textContent = 'Copy';
  copyBtn.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(`curl -i '${new URL(endpoint, window.location.origin).href}'`);
      copyBtn.textContent = 'Copied';
      setTimeout(() => { copyBtn.textContent = 'Copy'; }, 1500);
    } catch { copyBtn.textContent = 'Select'; }
  });
  snippet.append(snippetCode, copyBtn);
  el.append(snippet);
}

function selectLaneRow(lane, key) {
  laneState.selected[lane] = key;
  const { rows } = laneState.cache[lane] || { rows: [] };
  const row = rows.find((entry) => entry.key === key);
  if (!row) return;
  renderLaneList(lane);
  renderLaneDetail(lane, row);
}

function renderLaneScreen(lane) {
  const { data, rows } = laneState.cache[lane];
  const banner = byId('lane-banner');
  const selected = rows.find((row) => row.key === laneState.selected[lane]) || rows[0];
  if (selected) laneState.selected[lane] = selected.key;
  renderLaneList(lane);
  if (selected) renderLaneDetail(lane, selected); else byId('lane-detail').replaceChildren();
  const qualifies = rows.some((row) => LANES[lane].qualifies.includes(row.label));
  banner.hidden = qualifies;
  if (!qualifies) {
    const closest = rows.filter((row) => row.label === 'WAIT').slice(0, 3);
    const lead = document.createElement('span');
    lead.className = 'lane-note-lead';
    lead.textContent = 'Nothing qualifies right now';
    const nodes = [lead];
    if (closest.length) {
      const sep = document.createElement('span');
      sep.className = 'lane-note-sep';
      sep.textContent = 'closest';
      nodes.push(sep);
      for (const row of closest) {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'lane-note-chip';
        chip.textContent = row.asset;
        chip.title = row.reason;
        chip.addEventListener('click', () => selectLaneRow(lane, row.key));
        nodes.push(chip);
      }
    }
    banner.replaceChildren(...nodes);
  }
  byId('lane-status').textContent = `${rows.length} verdicts · profile: ${laneState.risk}${data?.generated_at ? ` · generated ${data.generated_at}` : ''}`;
  tickLaneClock();
}

async function showLaneScreen(lane) {
  laneState.screen = lane;
  byId('screen-routes').hidden = true;
  byId('screen-lane').hidden = false;
  byId('lane-title').textContent = LANES[lane].title;
  byId('lane-sub').textContent = LANES[lane].sub;
  if (laneState.cache[lane]) {
    renderLaneScreen(lane);
  } else {
    // Never leave the previous lane's rows on screen while this one loads.
    byId('lane-banner').hidden = true;
    byId('lane-list').replaceChildren();
    byId('lane-detail').replaceChildren();
    byId('lane-status').textContent = 'Loading lane…';
    byId('lane-updated').textContent = '';
  }
  try {
    await fetchLaneRows(lane);
    if (laneState.screen !== lane) return; // user switched lanes while this was loading
    renderLaneScreen(lane);
  } catch {
    if (laneState.screen !== lane) return;
    if (!laneState.cache[lane]) {
      byId('lane-status').textContent = 'Lane unavailable right now (file not synced yet).';
      byId('lane-detail').replaceChildren();
    }
  }
}

function showRoutesScreen() {
  laneState.screen = 'routes';
  byId('screen-routes').hidden = false;
  byId('screen-lane').hidden = true;
}

// Every route: groups fold open/closed (Top pick starts open); cards tilt toward the pointer.
const routeGroupsOpen = new Set(['TOP_PICK']);
const reduceMotion = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
function addRouteTilt(card) {
  if (reduceMotion) return;
  card.addEventListener('pointermove', (event) => {
    if (event.pointerType !== 'mouse') return;
    const box = card.getBoundingClientRect();
    const x = (event.clientX - box.left) / box.width - 0.5;
    const y = (event.clientY - box.top) / box.height - 0.5;
    card.style.setProperty('--ry', `${(x * 7).toFixed(2)}deg`);
    card.style.setProperty('--rx', `${(-y * 7).toFixed(2)}deg`);
  });
  card.addEventListener('pointerleave', () => {
    card.style.setProperty('--ry', '0deg');
    card.style.setProperty('--rx', '0deg');
  });
}

async function loadAllRoutes() {
  try {
    const response = await fetch(`/v1/routes?risk=${laneState.risk}`);
    if (!response.ok) throw new Error(String(response.status));
    const data = await response.json();
    text('routes-count', `${data.count} routes · ${data.profile}`);
    const venueForRoute = (route) => {
      if (route.poolId) return `https://www.saucerswap.finance/pool/${route.poolId}`;
      if (route.id === 'stader-hbarx') return 'https://hashscan.io/mainnet/contract/0.0.1412503';
      if (route.id === 'native-hbar-staking') return 'https://hashscan.io/mainnet/contract/0.0.800';
      return null;
    };
    const kindForRoute = (route) => {
      if (route.poolId) return 'SaucerSwap pool';
      if (route.id === 'stader-hbarx') return 'Liquid staking';
      if (route.id === 'native-hbar-staking') return 'Native staking';
      if (/vault/i.test(route.id || '')) return 'Vault';
      if (/bonzo|hli|lend/i.test(route.id || '')) return 'Lending';
      return 'Protocol';
    };
    const grouped = new Map();
    for (const route of data.routes) {
      if (!grouped.has(route.label)) grouped.set(route.label, []);
      grouped.get(route.label).push(route);
    }
    const groupKeys = [...VERDICT_ORDER.filter((key) => grouped.has(key)), ...[...grouped.keys()].filter((key) => !VERDICT_ORDER.includes(key))];
    byId('routes-rows').replaceChildren(...groupKeys.map((label) => {
      const section = document.createElement('section');
      section.className = 'route-group';
      section.dataset.label = label;
      const head = document.createElement('header');
      head.className = 'route-group-head';
      head.tabIndex = 0;
      head.setAttribute('role', 'button');
      const heading = document.createElement('h3');
      heading.textContent = VERDICT_LABELS[label] || label;
      const count = document.createElement('span');
      count.className = 'route-group-count';
      const n = grouped.get(label).length;
      count.textContent = `${n} route${n === 1 ? '' : 's'}`;
      const peek = document.createElement('span');
      peek.className = 'route-peek';
      peek.setAttribute('aria-hidden', 'true');
      peek.replaceChildren(...grouped.get(label).map((route) => {
        const chip = document.createElement('span');
        chip.textContent = route.asset;
        return chip;
      }));
      const line = document.createElement('span');
      line.className = 'route-group-line';
      const chevron = document.createElement('span');
      chevron.className = 'route-chevron';
      chevron.setAttribute('aria-hidden', 'true');
      chevron.textContent = '▾';
      head.append(heading, count, peek, line, chevron);
      const setOpen = (open) => {
        section.dataset.open = String(open);
        head.setAttribute('aria-expanded', String(open));
        head.title = open ? 'Tap to fold up' : 'Tap to open';
        if (open) routeGroupsOpen.add(label); else routeGroupsOpen.delete(label);
      };
      setOpen(routeGroupsOpen.has(label));
      head.addEventListener('click', () => setOpen(section.dataset.open !== 'true'));
      head.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); setOpen(section.dataset.open !== 'true'); } });
      const fold = document.createElement('div');
      fold.className = 'route-fold';
      const grid = document.createElement('div');
      grid.className = 'route-cards';
      grid.replaceChildren(...grouped.get(label).map((route, index) => {
        const venue = venueForRoute(route);
        const pool = route.poolId ? currentPools.find((entry) => entry.poolId === route.poolId) : null;
        const card = document.createElement('article');
        card.className = 'route-card';
        card.tabIndex = 0;
        card.style.setProperty('--i', String(index));
        addRouteTilt(card);
        const open = () => {
          if (pool && currentOffer) {
            showPool(pool, currentOffer);
            byId('desk').scrollIntoView({ behavior: 'smooth', block: 'start' });
          } else if (venue) {
            window.open(venue, '_blank', 'noopener');
          }
        };
        card.addEventListener('click', open);
        card.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); open(); } });
        const top = document.createElement('div');
        top.className = 'route-card-top';
        const name = document.createElement('strong');
        name.textContent = route.asset;
        const apr = document.createElement('span');
        apr.className = 'route-apr';
        apr.textContent = route.apr30 != null ? `${route.apr30.toFixed(2)}%` : '—';
        apr.title = '30-day net APR';
        top.append(name, apr);
        const badge = document.createElement('span');
        badge.className = 'verdict-badge';
        badge.dataset.label = route.label;
        badge.textContent = route.label;
        const reason = document.createElement('p');
        reason.className = 'route-reason';
        reason.textContent = route.reason || '—';
        reason.title = route.reason || '';
        const foot = document.createElement('div');
        foot.className = 'route-card-foot';
        const kind = document.createElement('span');
        kind.textContent = kindForRoute(route);
        foot.append(kind);
        if (venue) {
          const link = document.createElement('a');
          link.href = venue;
          link.target = '_blank';
          link.rel = 'noopener';
          link.textContent = 'Open venue ↗';
          link.addEventListener('click', (event) => event.stopPropagation());
          foot.append(link);
        }
        card.append(top, badge, reason, foot);
        return card;
      }));
      fold.append(grid);
      section.append(head, fold);
      return section;
    }));
  } catch {
    text('routes-count', 'unavailable');
  }
}

async function reloadPools() {
  try {
    const response = await fetch(`/v1/pools?risk=${laneState.risk}`);
    if (!response.ok) return;
    const { pools, offer, profile: nextProfile, sizeScale: nextSizeScale } = await response.json();
    if (nextProfile) currentProfile = nextProfile;
    if (nextSizeScale != null) currentSizeScale = nextSizeScale;
    currentPools = pools;
    currentOffer = offer;
    renderPoolList();
    renderDistribution(pools);
    renderBestCard();
    if (pools[0]) showPool(pools[0], offer);
    text('kpi-routes-value', String(pools.length));
  } catch { /* keep current list */ }
}

function tickLaneClock() {
  const lane = laneState.screen;
  const el = document.getElementById('lane-updated');
  if (!el || lane === 'routes') return;
  const fetchedAt = laneState.fetchedAt[lane];
  if (!fetchedAt) { el.textContent = ''; return; }
  const ageSec = Math.max(0, Math.floor((Date.now() - fetchedAt) / 1000));
  const period = LANES[lane].period;
  const remain = period - (ageSec % period);
  const mm = Math.floor(remain / 60);
  const ss = String(remain % 60).padStart(2, '0');
  el.textContent = ageSec > period * 1.5
    ? `updated ${ageSec}s ago · refresh overdue`
    : `updated ${ageSec}s ago · next refresh in ${mm}:${ss}`;
}

setInterval(tickLaneClock, 1000);
setInterval(async () => {
  const lane = laneState.screen;
  if (lane === 'routes') return;
  const before = new Map((laneState.cache[lane]?.rows ?? []).map((row) => [row.key, row.label]));
  try {
    const { rows } = await fetchLaneRows(lane);
    if (laneState.screen !== lane) return;
    const changed = new Set(rows.filter((row) => before.has(row.key) && before.get(row.key) !== row.label).map((row) => row.key));
    renderLaneList(lane, changed);
    const selected = rows.find((row) => row.key === laneState.selected[lane]);
    if (selected && changed.has(selected.key)) renderLaneDetail(lane, selected);
    tickLaneClock();
  } catch { /* keep stale rows visible */ }
}, 60000);

let lastFeedSeq = 0;
async function pollFeed() {
  if (!ledgerTopicId) return;
  try {
    const response = await fetch(`https://testnet.mirrornode.hedera.com/api/v1/topics/${ledgerTopicId}/messages?limit=20&order=desc`);
    if (!response.ok) return;
    const { messages } = await response.json();
    const events = (messages ?? []).map((message) => {
      try {
        const bytes = Uint8Array.from(atob(message.message), (c) => c.charCodeAt(0));
        return { sequence: Number(message.sequence_number), ...JSON.parse(new TextDecoder().decode(bytes)) };
      } catch { return null; }
    }).filter(Boolean);
    const maxSeq = events.reduce((max, e) => Math.max(max, e.sequence), 0);
    if (!lastFeedSeq) { lastFeedSeq = maxSeq; return; }
    const fresh = events.filter((e) => e.sequence > lastFeedSeq).sort((a, b) => a.sequence - b.sequence);
    if (!fresh.length) return;
    lastFeedSeq = maxSeq;
    const list = byId('books-list');
    for (const event of fresh) {
      const item = makeLedgerItem(event);
      item.classList.add('feed-in');
      list.prepend(item);
    }
    while (list.children.length > 12) list.lastElementChild.remove();
  } catch { /* feed is best-effort */ }
}
setInterval(pollFeed, 20000);

for (const button of document.querySelectorAll('[data-screen]')) {
  button.addEventListener('click', () => {
    for (const candidate of document.querySelectorAll('[data-screen]')) {
      candidate.setAttribute('aria-pressed', String(candidate === button));
    }
    if (button.dataset.screen === 'routes') showRoutesScreen();
    else showLaneScreen(button.dataset.screen);
  });
}

for (const button of document.querySelectorAll('[data-risk]')) {
  button.addEventListener('click', async () => {
    laneState.risk = button.dataset.risk;
    for (const candidate of document.querySelectorAll('[data-risk]')) {
      candidate.setAttribute('aria-pressed', String(candidate === button));
    }
    laneState.cache = {};
    await reloadPools();
    await loadAllRoutes();
    if (laneState.screen !== 'routes') await showLaneScreen(laneState.screen);
  });
}

for (const link of document.querySelectorAll('a[data-nav]')) {
  link.addEventListener('click', () => {
    for (const candidate of document.querySelectorAll('.rail-nav a[data-nav]')) {
      candidate.setAttribute('aria-current', String(candidate === link));
    }
    if (link.dataset.nav === 'verdicts') showRoutesScreen();
  });
}

byId('lane-search').addEventListener('input', (event) => {
  laneState.query = event.target.value.trim().toLowerCase();
  if (laneState.screen !== 'routes' && laneState.cache[laneState.screen]) renderLaneList(laneState.screen);
});

const askInputById = byId('ask-question');
const askCodeById = byId('ask-command');
function renderAskCommand() {
  const question = (askInputById.value || '').trim() || 'Where should I put 1 HBAR conservatively?';
  const body = JSON.stringify({ question }).replaceAll("'", '');
  askCodeById.textContent = `curl -i -X POST '${window.location.origin}/ask' -H 'content-type: application/json' -d '${body}'`;
}
askInputById.addEventListener('input', renderAskCommand);
for (const chip of document.querySelectorAll('[data-ask-question]')) {
  chip.addEventListener('click', () => {
    askInputById.value = chip.dataset.askQuestion;
    renderAskCommand();
    askInputById.focus();
  });
}
renderAskCommand();
byId('ask-copy').addEventListener('click', async () => {
  const button = byId('ask-copy');
  try {
    await navigator.clipboard.writeText(askCodeById.textContent);
    button.textContent = 'Copied';
    setTimeout(() => { button.textContent = 'Copy request'; }, 1500);
  } catch { button.textContent = 'Select the text'; }
});

// Hovering the wordmark replays the HX merge + swoop (fresh clone restarts CSS animations)
const wordmarkEl = document.querySelector('.wordmark');
wordmarkEl?.addEventListener('mouseenter', () => {
  const svg = wordmarkEl.querySelector('.brand-mark svg');
  if (svg) svg.replaceWith(svg.cloneNode(true));
});

let demoPoll = null;
function renderDemoStatus(status) {
  const log = document.getElementById('demo-log');
  if (!log) return;
  log.hidden = false;
  log.textContent = (status.lines ?? []).join('\n') + (status.running ? '\n…' : '');
  if (status.error) log.textContent += `\nError: ${status.error}`;
  log.scrollTop = log.scrollHeight;
}
function renderRecordedRun(log, data) {
  const line = (text) => log.append(document.createTextNode(`${text}\n`));
  const link = (label, href) => {
    const anchor = document.createElement('a');
    anchor.href = href; anchor.target = '_blank'; anchor.rel = 'noopener';
    anchor.textContent = label;
    log.append(document.createTextNode('  '), anchor, document.createTextNode('\n'));
  };
  log.textContent = '';
  line(data.error);
  const run = data.recordedRun ?? {};
  if (run.executed) {
    line(`\nExecuted: ${run.executed.pair} (${run.executed.verdict}), ${run.executed.at}`);
    if (run.executed.swapLink) link('Swap on HashScan', run.executed.swapLink);
    run.executed.hcsLinks.forEach((href, index) => link(`HCS message ${index + 1}`, href));
  }
  if (run.refusal) {
    line(`\nRefused by guardrails: ${run.refusal.pair} (${run.refusal.verdict}), ${run.refusal.at}`);
    run.refusal.hcsLinks.forEach((href, index) => link(`HCS message ${index + 1}`, href));
  }
  if (!run.executed && !run.refusal) line('No recorded run yet. Past runs are on the HCS ledger:');
  if (run.hcsTopic) link('HCS ledger topic', run.hcsTopic);
}
const demoBtn = document.getElementById('demo-run-btn');
demoBtn?.addEventListener('click', async () => {
  const log = document.getElementById('demo-log');
  log.hidden = false;
  log.textContent = 'Starting live agent run…\n';
  demoBtn.disabled = true;
  try {
    const response = await fetch('/demo/run', { method: 'POST' });
    const data = await response.json().catch(() => ({}));
    if (data.status) renderDemoStatus(data.status);
    if (data.limitReached) { renderRecordedRun(log, data); demoBtn.disabled = false; return; }
    if (!response.ok && data.error) log.textContent += `${data.error}\n`;
    if (response.status !== 202 && response.status !== 409) { demoBtn.disabled = false; return; }
  } catch {
    log.textContent += 'Could not reach the desk server.\n';
    demoBtn.disabled = false;
    return;
  }
  clearInterval(demoPoll);
  demoPoll = setInterval(async () => {
    try {
      const status = await (await fetch('/demo/status')).json();
      renderDemoStatus(status);
      if (!status.running) {
        clearInterval(demoPoll);
        demoBtn.disabled = false;
        if (status.done && currentLedger) { loadBooks(currentLedger); reloadPools(); loadAllRoutes(); }
      }
    } catch { /* keep polling */ }
  }, 2000);
});

loadAllRoutes();