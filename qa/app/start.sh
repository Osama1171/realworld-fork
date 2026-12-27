#!/usr/bin/env bash
# Starts the API and the frontend built by build.sh, and stops both when either stops.
set -euo pipefail
trap 'kill 0' EXIT
node dist/apps/api/main.js &
npx vite preview --config apps/demo/vite.config.ts --outDir ../../dist/apps/demo --port 4300 --strictPort apps/demo &
wait -n
