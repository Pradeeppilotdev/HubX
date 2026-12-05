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

// ---- All-lanes board (ETH / memes / price / oracle) ----
const LANES = {
  eth: { url: '/v1/eth/verdicts', qualifies: ['HOT', 'HOT_STRETCHED'] },
  meme: { url: '/v1/meme/verdicts', qualifies: ['TOP_PICK', 'SUPPLY', 'HOT', 'HOT_STRETCHED'] },
  price: { url: '/v1/price/verdicts', qualifies: ['BUY_ZONE', 'SHORT_ZONE', 'LONG', 'SHORT'] },
  oracle: { url: '/v1/oracle', qualifies: ['OK', 'TIGHT', 'NONE'] },
};

function formatAction(action) {
  if (action == null) return '—';
  if (typeof action === 'string') return action.slice(0, 80);
  return String(action.line || action.instruction || action.type || action.action || '—').slice(0, 80);
}

function shortAsset(asset) {
  const value = String(asset ?? '—');
  return /^0x[0-9a-fA-F]{40}$/.test(value) ? `${value.slice(0, 6)}…${value.slice(-4)}` : value;
}

function laneRowsFor(lane, data) {
  if (lane === 'oracle') {
    return (Array.isArray(data?.pools) ? data.pools : []).map((pool) => ({
      asset: pool.pair || pool.pool_id || '—',
      label: pool.flag || '—',
      reason: pool.reason || '—',
      action: pool.divergence_pct == null ? '—' : `${pool.divergence_pct}% divergence`,
    }));
  }
  const items = Array.isArray(data) ? data : (data?.verdicts ?? []);
  return items.map((verdict) => ({
    asset: shortAsset(verdict.readings?.symbol || verdict.asset || verdict.id),
    label: verdict.label || '—',
    reason: verdict.reason || '—',
    action: formatAction(verdict.action),
  }));
}

async function loadLane(lane) {
  const config = LANES[lane];
  for (const button of document.querySelectorAll('[data-lane]')) {
    button.setAttribute('aria-pressed', String(button.dataset.lane === lane));
  }
  const rowsEl = document.getElementById('lane-rows');
  const banner = document.getElementById('lane-banner');
  const laneStatus = document.getElementById('lane-status');
  banner.hidden = true;
  rowsEl.replaceChildren();
  laneStatus.textContent = 'Loading lane…';
  try {
    const response = await fetch(config.url);
    if (!response.ok) throw new Error(String(response.status));
    const data = await response.json();
    const rows = laneRowsFor(lane, data);
    rowsEl.replaceChildren(...rows.slice(0, 50).map((row) => {
      const tr = document.createElement('tr');
      const assetCell = document.createElement('td');
      assetCell.textContent = row.asset;
      const labelCell = document.createElement('td');
      const badge = document.createElement('span');
      badge.className = 'verdict-badge';
      badge.dataset.label = row.label;
      badge.textContent = row.label;
      labelCell.append(badge);
      const reasonCell = document.createElement('td');
      reasonCell.textContent = row.reason;
      reasonCell.title = row.reason;
      const actionCell = document.createElement('td');
      actionCell.textContent = row.action;
      tr.append(assetCell, labelCell, reasonCell, actionCell);
      return tr;
    }));
    const qualifies = rows.some((row) => config.qualifies.includes(row.label));
    if (!qualifies) {
      const closest = rows.filter((row) => row.label === 'WAIT').slice(0, 3);
      banner.hidden = false;
      banner.textContent = closest.length
        ? `NOTHING_QUALIFIES on the ${lane} lane right now. Closest WAITs: ${closest.map((row) => `${row.asset} — ${row.reason}`).join(' · ')}`
        : `NOTHING_QUALIFIES on the ${lane} lane right now.`;
    }
    const generated = data?.generated_at ? ` Generated ${data.generated_at}.` : '';
    laneStatus.textContent = `${rows.length} verdicts on the ${lane} lane.${generated}`;
  } catch {
    laneStatus.textContent = `Lane unavailable right now (file not synced yet). The Hedera routes lane above is unaffected.`;
  }
}

for (const button of document.querySelectorAll('[data-lane]')) {
  button.addEventListener('click', () => loadLane(button.dataset.lane));
}
loadLane('eth');
