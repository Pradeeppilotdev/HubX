export const RISK_PROFILES = ['conservative', 'balanced', 'aggressive'];

export function normalizeRisk(risk) {
  return RISK_PROFILES.includes(risk) ? risk : 'balanced';
}

export function sizeScaleFor(risk) {
  return risk === 'conservative' ? 0.25 : 1;
}

const CONSERVATIVE_LABELS = {
  eth: ['HOT'],
  meme: ['TOP_PICK', 'SUPPLY', 'HOT'],
  price: ['BUY_ZONE'],
  oracle: ['OK', 'TIGHT'],
  routes: ['TOP_PICK', 'SUPPLY'],
  pools: ['TOP_PICK', 'SUPPLY'],
};

function isThinPool(item) {
  return item?.readings?.thin_pool === true || item?.readings?.thinPool === true;
}

function isUntrusted(item) {
  if (item?.label === 'UNTRUSTED') return true;
  const trust = item?.readings?.trust;
  return trust?.verdict === 'UNTRUSTED' || trust?.status === 'UNTRUSTED' || trust?.trusted === false;
}

/**
 * Profile filter over lane verdict rows. Verdicts themselves never change:
 * conservative only admits the strongest labels and drops thin-pool /
 * untrusted rows; balanced is today's output; aggressive keeps everything
 * (including HOT_STRETCHED / thin pools, with their own caps upstream).
 */
export function applyRisk(lane, rows, risk) {
  const profile = normalizeRisk(risk);
  const sizeScale = sizeScaleFor(profile);
  if (profile !== 'conservative') return { rows, profile, sizeScale };
  const allowed = CONSERVATIVE_LABELS[lane] ?? [];
  const filtered = (rows ?? []).filter((item) => {
    const label = lane === 'oracle' ? item.flag : (item.label ?? item.verdict);
    if (!allowed.includes(label)) return false;
    if (lane === 'oracle') return true;
    if (isThinPool(item) || isUntrusted(item)) return false;
    return true;
  });
  return { rows: filtered, profile, sizeScale };
}
