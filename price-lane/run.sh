#!/usr/bin/env bash
# One full pass of the price lane.
cd "$(dirname "$0")"
exec python3 src/run.py
