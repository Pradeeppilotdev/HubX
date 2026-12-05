#!/usr/bin/env bash
# routes supervisor: hourly incremental refresh + engine run.
#
#   bash loop.sh            # loop forever, running every hour (for the "routes" tmux session)
#   bash loop.sh --once     # run a single iteration and exit (for manual/verification runs)
#
# Each cycle (locked, so at most one cycle runs at a time):
#   1) refresh.js  — fetch Mirror Node events newer than the last stored report end,
#      decode/price/append them, roll the 60-day window, rewrite the backfill (atomic),
#      and re-verify one pool against an independent fresh fetch.
#   2) run.js      — score the routes and write out/routes.json + out/REPORT.md.
#
# Guarded by: a per-cycle mkdir lock, a MemAvailable preflight (avoid OOM on the
# small VPS), and 429/5xx backoff inside refresh.js + a 300s retry here.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"
mkdir -p logs out

LOG="logs/loop.log"
DATA="market-backfill-v2.json"
VERIFY_CID="0.0.5328590"          # pool re-verified against a fresh fetch each cycle
NODE="node --max-old-space-size=700"
INTERVAL="${INTERVAL:-3600}"      # seconds between cycles (hourly)
RETRY_AFTER_FAIL=300
MIN_AVAIL_KB="${MIN_AVAIL_KB:-750000}"  # ~732MB free before a cycle (refresh ~512MB, run ~615MB)
ONCE=0
[ "${1:-}" = "--once" ] && ONCE=1

ts() { date -u +%FT%TZ; }
avail_kb() { awk '/^MemAvailable:/{print $2}' /proc/meminfo; }

# --- per-cycle lock (atomic mkdir) ---
LOCK="logs/.lock"
acquire_lock() {
  if mkdir "$LOCK" 2>/dev/null; then echo $$ >"$LOCK/pid"; return 0; fi
  local holder
  holder="$(cat "$LOCK/pid" 2>/dev/null || true)"
  if [ -n "${holder:-}" ] && kill -0 "$holder" 2>/dev/null; then return 1; fi  # live holder
  rm -rf "$LOCK" 2>/dev/null || true      # stale lock from a dead process
  mkdir "$LOCK" 2>/dev/null && { echo $$ >"$LOCK/pid"; return 0; }
  return 1
}
release_lock() { rm -rf "$LOCK" 2>/dev/null || true; }

_run_once_body() {
  local t0=$SECONDS
  echo "=== RUN START $(ts) avail=$(avail_kb)KB verify=$VERIFY_CID ===" >>"$LOG"
  $NODE refresh.js --input "$DATA" --verify "$VERIFY_CID" >>"$LOG" 2>&1
  local rc_refresh=$?
  $NODE run.js --input "$DATA" >>"$LOG" 2>&1
  local rc_run=$?
  echo "=== RUN END $(ts) dur=$((SECONDS - t0))s refresh_rc=$rc_refresh run_rc=$rc_run avail_after=$(avail_kb)KB ===" >>"$LOG"
  return $(( rc_refresh + rc_run ))
}

run_once() {
  local av
  av="$(avail_kb)"
  if [ "${av:-0}" -lt "$MIN_AVAIL_KB" ]; then
    echo "$(ts) SKIP: MemAvailable ${av}KB < ${MIN_AVAIL_KB}KB (avoid OOM)" >>"$LOG"
    return 1
  fi
  if ! acquire_lock; then
    echo "$(ts) SKIP: another cycle is in progress (pid $(cat "$LOCK/pid" 2>/dev/null || echo '?'))" >>"$LOG"
    return 1
  fi
  _run_once_body
  local rc=$?
  release_lock
  return $rc
}

if [ "$ONCE" = 1 ]; then
  run_once; rc=$?
  [ "$rc" -eq 0 ] && echo "$(ts) --once done (rc=0)" >>"$LOG"
  exit "$rc"
fi

echo "$(ts) supervisor started pid=$$ session=$(tmux display -p '#{session_name}' 2>/dev/null || echo '?') interval=${INTERVAL}s" >>"$LOG"
trap release_lock EXIT   # if killed mid-cycle, drop the lock we may be holding
while true; do
  if run_once; then sleep "$INTERVAL"; else echo "$(ts) cycle failed/skipped; retry in ${RETRY_AFTER_FAIL}s" >>"$LOG"; sleep "$RETRY_AFTER_FAIL"; fi
done
