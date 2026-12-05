#!/usr/bin/env bash
set -u
ORACLE_DIR="$(cd "$(dirname "$0")" && pwd)"
while true; do
  "$ORACLE_DIR/run.sh" || true
  sleep 900
done
