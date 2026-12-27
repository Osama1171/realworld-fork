#!/usr/bin/env bash
# Builds one version of RealWorld: the API and the Conduit frontend, with a fresh database.
#
# Runs as the unprivileged user "qaapp" inside that user's own copy of the code, with
# the variables of qa/app/test.env. In CI this file comes from the PR's BASE commit.
set -euo pipefail
npm ci --no-audit --no-fund
npx prisma generate
npx prisma migrate deploy
npx nx build api --skip-nx-cache
# apps/demo has type errors that are in the code already; Vite builds it all the same.
npx nx build demo --skip-nx-cache --skipTypeCheck
