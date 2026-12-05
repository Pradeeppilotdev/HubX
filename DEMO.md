# HubX demo runbook (≤5 min) — the agent is the presentation

The dashboard is the stage. The live trader agent is the demo: it resolves
`hubxdesk.eth`, buys a verdict with x402 on Hedera, buys a paid LLM rationale,
passes deterministic guardrails, executes a testnet swap, refuses an AVOID
pool — and books every step to HCS where the dashboard reads it back live.

## Before you record (morning-of checklist)

- [ ] Hard-refresh the desk (Cmd+Shift+R); dark mode on.
- [ ] Terminal 1 (repo root): `export HUBX_DESK_URL=https://3000-agqyg74ce2kalsrwylfztsupou.instabox.tech`
- [ ] Run the full demo once: `npm run desk:demo -- --budget 0.5`
  (verified 2026-12-05: ENS resolved, SAUCE/HBAR picked, LLM `supply`,
  swap `SUCCESS 0.0.11740066@1796490944.823456999`, BONZO rejected,
  books ticked to 26 calls / 83 events).
- [ ] Screenshot stills as backup: best-route hero, Ledger books, HCS topic page.
- [ ] Quiet browser tab(s) closed; notifications off; recording at 1080p+.

## Timeline

### 0:00–0:30 — Hook (dashboard, top)
On the Best-route hero card. Say:
> "HubX is a market desk for agents. It scores every SaucerSwap route against
> Hedera staking — and sells each verdict for 0.01 USDC over x402. This is
> the current top pick: SAUCE/HBAR, 33.62% net APR over 30 days."

Point at the KPI strip: pools scored, guardrail blocks, paid calls, ledger events.

### 0:30–1:00 — Identity (sidebar Agent identity card)
Hover the card. Say:
> "The desk has a name and a passport: hubxdesk.eth on ENS, and ERC-8004
> agent #319 registered on Hedera. That ENS name carries the agent's
> endpoint and payment preferences — watch the agent resolve it live."

### 1:00–2:30 — The agent acts (terminal, the centerpiece)
Run, narrating each block as it prints:

```
npm run desk:demo -- --budget 0.5
```

1. `ensProfile` prints — "It resolved hubxdesk.eth and read the payment
   preferences from ENS text records. No hardcoded URL."
2. `picked` — "Under conservative rules (≥$100k liquidity, ≤5% max loss) it
   chose SAUCE/HBAR TOP_PICK, paid 0.01 USDC via x402 for the verdict, and
   0.003 USDC more for an LLM rationale — the model proposed `supply`, but
   the deterministic guardrail cap is the final authority."
3. `swap: SUCCESS` + transaction id — "0.395 HBAR supplied into the
   SaucerSwap V2 pool on Hedera testnet. Sentences like 'the agent traded'
   are usually vibes; this one settles."
4. `guardrailDemo` — "Same run, second pool: HBAR/BONZO is AVOID, decision
   `reject / verdict_avoid`. The agent bought the verdict and still refused
   to trade. That refusal is also booked."

### 2:30–3:15 — Proof on the dashboard (refresh Ledger books)
Hard-refresh / scroll to Ledger books. Point at counters ticking up, the
Daily books bar for today (earned vs spent), and the Agent activity feed:
new `#seq Verdict sold / Verdict purchased / Trade executed / Trade rejected`
rows sliding in. Open the HCS topic link once:
> "Every paid call, purchase and guarded trade is a Hedera Consensus Service
> message. The dashboard reads the topic live — these numbers are the chain
> talking, not the frontend."

### 3:15–4:00 — Breadth (lane tabs, 10 seconds each)
- **DeFi routes:** grouped cards (Top pick / Supply / Wait / Avoid) — "every
  route, including the ones we tell you to avoid."
- **ETH tokens / Native memes:** list-left/detail-right verdicts with stat
  tiles and venue click-throughs. On Native memes, show the honest
  `NOTHING_QUALIFIES` banner: "When nothing qualifies, the desk says so and
  names the closest WAITs. It never invents a trade."
- **Oracle:** "Live HBAR/USD reference prices vs SaucerSwap pools — divergence
  blocks trades before they happen."
- Click **Conservative** risk once: lists shrink, Agent action panel shows
  `size ×0.25`. "Same verdicts, profile-sized advice — the API takes
  `?risk=` too."

### 4:00–4:30 — Ask the desk (paid natural language)
Show the composer + suggestion chips and the labelled
`Agent API call — what a buyer agent runs` curl block. Say:
> "Agents can also just ask, in English — POST /ask, paid per call. The
> model may only cite verdict ids that exist in the live lane data;
> invented citations are filtered by construction, and a deterministic
> answer backs it up when the model is down."

### 4:30–5:00 — Close (Proof strip + identity)
On the three proof steps: testnet payment settled → verdict delivered from
mainnet evidence → recorded on HCS. End on the identity card:
> "HubX: scored verdicts, paid per call on Hedera, an agent that trades
> under guardrails, and a ledger anyone can audit. hubxdesk.eth — come and
> buy a verdict."

## Fallback ladder (if something misbehaves on camera)

1. **LLM 502/429** (Rhizo free rail is rate-limited): the demo retries once;
   if inference still fails the agent trades deterministically and records
   `inferenceError` — narrate it as the designed fallback, don't apologize.
2. **Size reject** (`size_exceeds_guardrail` at the default 1 HBAR budget —
   cap was 0.899 HBAR on SAUCE/HBAR): re-run with `--budget 0.5`. A reject
   first is also fine live: "watch it refuse its own top pick on size."
3. **Public desk unreachable:** start `npm run desk` locally (repo `.env` has
   the operator keys), unset `HUBX_DESK_URL`, re-run the demo — it defaults
   to `http://127.0.0.1:3000`.
4. **Mirror slow:** the books summary at demo end is best-effort; the HCS
   topic link itself is the ground truth — open it directly.
5. **Total terminal failure:** cut to the backup screenshots + the HCS topic
   page; narrate the recorded runs (seqs are public on the topic).

## Track mapping (say these words out loud)

- **Hedera:** x402 verdict payments settle on Hedera (testnet USDC);
  SaucerSwap V2 execution; HCS ledger topic `0.0.11740064` booking every
  call/purchase/trade/block; ERC-8004 agent registration on a Hedera
  contract (`0.0.7919997`); Pyth-preferred oracle divergence gate.
- **ENS:** `hubxdesk.eth` resolves the desk URL, MCP and agent-card
  endpoints, payment preferences and the ENSIP-25 agent registration —
  the demo's first action is reading all of it from ENS.
- **Revenue honesty:** headline revenue counts external settlements
  (Shopper ×2, Spread) booked as `fee_in`; the desk's own signal/feed
  purchases are booked `cost_out` and labelled swaps, never revenue.
