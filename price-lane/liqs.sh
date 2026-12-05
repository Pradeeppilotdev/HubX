#!/usr/bin/env bash
# Liquidation feed (SPEC 4d), restarts on disconnect. Start with:
#   tmux new-session -d -s price-liqs ~/hubx/price-lane/liqs.sh
cd "$(dirname "$0")"
mkdir -p logs data
while true; do
  python3 src/liqs.py >> logs/liqs.out 2>&1
  echo "$(date -u +%FT%TZ) liqs.py exited $?, reconnecting in 10s" >> logs/liqs.log
  sleep 10
done
