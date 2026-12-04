#!/usr/bin/env bash
# Stop cleanly: SIGINT lets the current job finish its transaction, then kill the session.
if ! tmux has-session -t eth-trading 2>/dev/null; then echo "not running"; exit 0; fi
tmux send-keys -t eth-trading C-c
sleep 5
tmux kill-session -t eth-trading 2>/dev/null
pkill -f "eth-trading/src/run.py" 2>/dev/null || true
echo "stopped"
