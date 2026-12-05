#!/usr/bin/env bash
# Start the eth-trading collectors in a detached tmux session (auto-restarts on crash; cursors resume from SQLite).
cd "$(dirname "$0")"
if tmux has-session -t eth-trading 2>/dev/null; then echo "already running (tmux attach -t eth-trading)"; exit 0; fi
mkdir -p logs data
tmux new-session -d -s eth-trading "while true; do python3 src/run.py >> logs/stdout.log 2>&1; echo \"\$(date -u +%FT%TZ) exited \$?, restarting in 15s\" >> logs/restarts.log; sleep 15; done"
echo "started: tmux session eth-trading"
