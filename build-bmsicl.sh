#!/bin/sh
# Build + reboot BMSICL API, then frontend, in that order (run ON the server).
# For the local-build flow, use ./deploy.sh from your machine instead.
#
# Container env, resource limits and defaults live in
# backend-bmsicl-software/scripts/prod-reboot_ba.sh.
# Override any default by exporting it first, e.g. DB_PASSWORD=secret sh build-bmsicl.sh

set -eu

DIR="$(cd -- "$(dirname -- "$0")" && pwd)"

echo "=== 1/2 BMSICL API ==="
sh "$DIR/backend-bmsicl-software/build-backend.sh"

echo "=== 2/2 BMSICL Frontend ==="
sh "$DIR/frontend/build-frontend.sh"

echo "=== Both builds complete ==="
