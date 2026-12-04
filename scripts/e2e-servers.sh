#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
pnpm exec concurrently --no-color --kill-others --names backend,frontend \
  "uv run --directory backend python -m backend.e2e" \
  "pnpm --dir frontend dev --bypass-lock --host 127.0.0.1 --port 4173 --strictPort"
