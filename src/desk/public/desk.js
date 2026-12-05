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
let fullRequest;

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
  identity.append(pair, version);
  const badge = document.createElement('span');
  badge.className = 'verdict-badge';
  showBadge(badge, pool.verdict);
  button.append(identity, badge);
  button.addEventListener('click', () => showPool(pool, offer));
  return button;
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

async function loadBooks(ledger) {
  if (!ledger?.topicId) return;
  const topicLink = document.getElementById('books-topic');
  ledgerTopicId = ledger.topicId;
  topicLink.href = `https://hashscan.io/testnet/topic/${encodeURIComponent(ledger.topicId)}`;
  try {
    const response = await fetch(`https://testnet.mirrornode.hedera.com/api/v1/topics/${encodeURIComponent(ledger.topicId)}/messages?limit=100&order=desc`);
    if (!response.ok) throw new Error();
    const { messages } = await response.json();
    const events = (messages ?? []).map((message) => {
      try {
        const bytes = Uint8Array.from(atob(message.message), (c) => c.charCodeAt(0));
        return { sequence: message.sequence_number, ...JSON.parse(new TextDecoder().decode(bytes)) };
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
    text('kpi-calls-sub', `${usdc(feeIn)} fee_in revenue`);
    text('kpi-ledger-value', String(events.length));
    text('kpi-ledger-sub', `${executed} executed · ${rejected} blocked`);
    const list = document.getElementById('books-list');
    list.replaceChildren(...events.slice(0, 6).map((event) => {
      const item = document.createElement('li');
      const details = event.details ?? {};
      const label = details.status ?? details.kind ?? details.verdict ?? '';
      item.textContent = `#${event.sequence} ${event.type}${label ? ` · ${label}` : ''}${details.poolId ? ` · ${details.poolId}` : ''}`;
      return item;
    }));
  } catch {
    text('books-trades', 'Ledger books are unavailable right now; the HCS topic link above has the raw record.');
  }
}

try {
  const response = await fetch('/v1/pools');
  if (!response.ok) throw new Error();
  const { pools, offer, ledger } = await response.json();
  loadBooks(ledger);
  if (!pools.length) {
    status.textContent = 'No pool verdicts are available in this snapshot.';
  } else {
    const price = Number(offer.amountAtomic) / 1e6;
    text('offer-price', `${price.toFixed(2)} testnet USDC`);
    text('pool-count', pools.length);
    list.replaceChildren(...pools.map(pool => makePoolButton(pool, offer)));
    showPool(pools[0], offer);
    const topPool = pools.find((pool) => pool.verdict === 'TOP_PICK') || pools[0];
    const verdictCounts = pools.reduce((counts, pool) => ({ ...counts, [pool.verdict]: (counts[pool.verdict] || 0) + 1 }), {});
    text('kpi-top-value', topPool.pair);
    text('kpi-top-sub', `${topPool.verdict} · ${topPool.apr30 != null ? `${topPool.apr30.toFixed(1)}% net APR (30d)` : '—'}`);
    text('kpi-routes-value', String(pools.length));
    text('kpi-routes-sub', `${verdictCounts.TOP_PICK || 0} top pick · ${verdictCounts.SUPPLY || 0} supply · ${verdictCounts.AVOID || 0} avoid`);
    document.getElementById('desk').hidden = false;
    document.getElementById('snapshot').hidden = false;
    status.hidden = true;
  }
} catch {
  status.textContent = 'Saved verdicts are unavailable. Reload to try again.';
}


// ---- Lane screens: list-left / detail-right per lane, live-updated ----
const LANES = {
  eth: { title: 'ETH lane', url: '/v1/eth/verdicts', period: 120, qualifies: ['HOT', 'HOT_STRETCHED'] },
  meme: { title: 'Meme lane', url: '/v1/meme/verdicts', period: 120, qualifies: ['TOP_PICK', 'SUPPLY', 'HOT', 'HOT_STRETCHED'] },
  price: { title: 'Price lane', url: '/v1/price/verdicts', period: 900, qualifies: ['BUY_ZONE', 'SHORT_ZONE'] },
  oracle: { title: 'Oracle lane', url: '/v1/oracle', period: 900, qualifies: ['OK', 'TIGHT', 'NONE'] },
};
const laneState = { screen: 'routes', risk: 'balanced', cache: {}, selected: {}, fetchedAt: {} };
let ledgerTopicId = null;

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
  return items.map((verdict) => ({
    key: verdict.id || verdict.asset,
    asset: shortAsset(verdict.readings?.symbol || verdict.asset || verdict.id),
    label: verdict.label || '—',
    reason: verdict.reason || '—',
    action: formatAction(verdict.action),
    raw: verdict,
  }));
}

async function fetchLaneRows(lane) {
  const response = await fetch(`${LANES[lane].url}?risk=${laneState.risk}`);
  if (!response.ok) throw new Error(String(response.status));
  const data = await response.json();
  laneState.cache[lane] = { data, rows: normalizeRows(lane, data) };
  laneState.fetchedAt[lane] = Date.now();
  return laneState.cache[lane];
}

function renderLaneList(lane, changedKeys = new Set()) {
  const list = byId('lane-list');
  const { rows } = laneState.cache[lane];
  list.replaceChildren(...rows.slice(0, 60).map((row) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = changedKeys.has(row.key) ? 'lane-item pulse' : 'lane-item';
    button.setAttribute('aria-pressed', String(laneState.selected[lane] === row.key));
    const name = document.createElement('span');
    name.className = 'lane-item-asset';
    name.textContent = row.asset;
    const badge = document.createElement('span');
    badge.className = 'verdict-badge';
    badge.dataset.label = row.label;
    badge.textContent = row.label;
    button.append(name, badge);
    button.addEventListener('click', () => selectLaneRow(lane, row.key));
    return button;
  }));
}

function renderLaneDetail(lane, row) {
  const el = byId('lane-detail');
  el.replaceChildren();
  const header = document.createElement('div');
  header.className = 'pool-header';
  const left = document.createElement('div');
  const code = document.createElement('p');
  code.className = 'code';
  code.textContent = shortAsset(row.raw.id || row.raw.pool_id || row.asset);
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
  for (const button of byId('lane-list').querySelectorAll('button')) {
    button.setAttribute('aria-pressed', String(button.textContent.includes(row.asset)));
  }
  renderLaneList(lane);
  renderLaneDetail(lane, row);
}

async function showLaneScreen(lane) {
  laneState.screen = lane;
  byId('screen-routes').hidden = true;
  byId('screen-lane').hidden = false;
  byId('lane-title').textContent = LANES[lane].title;
  const banner = byId('lane-banner');
  banner.hidden = true;
  byId('lane-status').textContent = 'Loading lane…';
  try {
    const { data, rows } = await fetchLaneRows(lane);
    renderLaneList(lane);
    const selected = rows.find((row) => row.key === laneState.selected[lane]) || rows[0];
    if (selected) {
      laneState.selected[lane] = selected.key;
      renderLaneList(lane);
      renderLaneDetail(lane, selected);
    }
    const qualifies = rows.some((row) => LANES[lane].qualifies.includes(row.label));
    if (!qualifies) {
      const closest = rows.filter((row) => row.label === 'WAIT').slice(0, 3);
      banner.hidden = false;
      banner.textContent = closest.length
        ? `NOTHING_QUALIFIES on the ${lane} lane right now. Closest WAITs: ${closest.map((row) => `${row.asset} — ${row.reason}`).join(' · ')}`
        : `NOTHING_QUALIFIES on the ${lane} lane right now.`;
    }
    byId('lane-status').textContent = `${rows.length} verdicts · profile: ${laneState.risk}${data?.generated_at ? ` · generated ${data.generated_at}` : ''}`;
    tickLaneClock();
  } catch {
    byId('lane-status').textContent = 'Lane unavailable right now (file not synced yet).';
    byId('lane-detail').replaceChildren();
  }
}

function showRoutesScreen() {
  laneState.screen = 'routes';
  byId('screen-routes').hidden = false;
  byId('screen-lane').hidden = true;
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
    byId('routes-rows').replaceChildren(...data.routes.map((route) => {
      const tr = document.createElement('tr');
      const assetCell = document.createElement('td');
      assetCell.textContent = route.asset;
      const labelCell = document.createElement('td');
      const badge = document.createElement('span');
      badge.className = 'verdict-badge';
      badge.dataset.label = route.label;
      badge.textContent = route.label;
      labelCell.append(badge);
      const reasonCell = document.createElement('td');
      reasonCell.textContent = route.reason || '—';
      reasonCell.title = route.reason || '';
      const aprCell = document.createElement('td');
      aprCell.textContent = route.apr30 != null ? `${route.apr30.toFixed(2)}%` : '—';
      const venueCell = document.createElement('td');
      const venue = venueForRoute(route);
      if (venue) {
        const link = document.createElement('a');
        link.href = venue;
        link.target = '_blank';
        link.rel = 'noopener';
        link.textContent = 'Open ↗';
        venueCell.append(link);
      } else {
        venueCell.textContent = '—';
      }
      tr.append(assetCell, labelCell, reasonCell, aprCell, venueCell);
      return tr;
    }));
  } catch {
    text('routes-count', 'unavailable');
  }
}

async function reloadPools() {
  try {
    const response = await fetch(`/v1/pools?risk=${laneState.risk}`);
    if (!response.ok) return;
    const { pools, offer } = await response.json();
    const list = byId('pool-list');
    list.replaceChildren(...pools.map((pool) => makePoolButton(pool, offer)));
    text('pool-count', String(pools.length));
    if (pools[0]) showPool(pools[0], offer);
    const topPool = pools.find((pool) => pool.verdict === 'TOP_PICK') || pools[0];
    if (topPool) {
      text('kpi-top-value', topPool.pair);
      text('kpi-top-sub', `${topPool.verdict} · ${topPool.apr30 != null ? `${topPool.apr30.toFixed(1)}% net APR (30d)` : '—'}`);
    }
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
      const item = document.createElement('li');
      item.className = 'feed-in';
      const details = event.details ?? {};
      const label = details.status ?? details.kind ?? details.verdict ?? '';
      item.textContent = `#${event.sequence} ${event.type}${label ? ` · ${label}` : ''}${details.poolId ? ` · ${details.poolId}` : ''}`;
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

loadAllRoutes();
