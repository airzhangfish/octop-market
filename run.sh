#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
export MARKET_PORT="${MARKET_PORT:-9000}"
exec python app.py
