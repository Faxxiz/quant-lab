#!/usr/bin/env bash
set -euo pipefail

test_dir="$(mktemp -d "${TMPDIR:-/tmp}/quant-lab-e2e.XXXXXX")"
trap 'rm -rf "$test_dir"' EXIT
export QUANT_LAB_E2E_DATABASE_PATH="$test_dir/market-data.sqlite"
pnpm --dir frontend exec playwright test
