#!/usr/bin/env bash
# Run run.sh every 15 minutes (aligned to :00/:15/:30/:45 UTC). Start with:
#   tmux new-session -d -s price-lane ~/hubx/price-lane/loop.sh
cd "$(dirname "$0")"
mkdir -p logs
while true; do
  # rotate the loop's own stdout log at 5 MB, keep 3
  if [ -f logs/loop.log ] && [ "$(stat -c %s logs/loop.log)" -gt 5000000 ]; then
    for i in 2 1; do [ -f logs/loop.log.$i ] && mv logs/loop.log.$i logs/loop.log.$((i+1)); done
    mv logs/loop.log logs/loop.log.1
  fi
  ./run.sh >> logs/loop.log 2>&1 || echo "$(date -u +%FT%TZ) run.sh exited $?" >> logs/loop.log
  now=$(date +%s); sleep $(( 900 - now % 900 ))
done
