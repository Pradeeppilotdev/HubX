#!/usr/bin/env bash
set -euo pipefail
ORACLE_DIR="$(cd "$(dirname "$0")" && pwd)"
HUBX_ROOT="$(cd "$ORACLE_DIR/.." && pwd)"
exec python3 "$ORACLE_DIR/oracle.py" --root "$HUBX_ROOT" "$@"
