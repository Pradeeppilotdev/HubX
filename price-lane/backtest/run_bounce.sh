#!/bin/bash
# BACKTEST: healthy-bounce long rule; runs unattended in tmux, writes out/BACKTEST_BOUNCE.md, applies the pre-set
# long_mode decision to config.local.json, then syncs the report to the pilot site.
cd "$(dirname "$0")"
LOG=logs/bounce.log
mkdir -p logs out
echo "=== BOUNCE RUN $(date -u +%FT%TZ)" > "$LOG"
if nice -n 10 python3 bounce_test.py >> "$LOG" 2>&1; then
  bash ~/hubx/sync-to-pilot.sh >> "$LOG" 2>&1 && echo "BOUNCE_SYNCED" >> "$LOG"
  echo "BOUNCE_DONE $(date -u +%FT%TZ)" >> "$LOG"
else
  echo "BOUNCE_FAILED $(date -u +%FT%TZ)" >> "$LOG"
fi
