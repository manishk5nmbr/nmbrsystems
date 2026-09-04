#!/bin/sh
# Build + reboot BMSICL API, then frontend, in that order.
# Docker -e flags override BMSICL/.env inside the API image.
# Override any default by exporting it first, e.g. DB_PASSWORD=secret sh build-bmsicl.sh
# Run from anywhere:  sh build-bmsicl.sh

set -eu

DIR="$(cd -- "$(dirname -- "$0")" && pwd)"

# Host env (or these defaults) override BMSICL/.env baked into the API image.
DOMAIN="${DOMAIN:-https://52.140.112.148}"
DOMAIN_SUFFIX="${DOMAIN_SUFFIX:-52.140.112.148}"
ALLOWED_HOSTS="${ALLOWED_HOSTS:-52.140.112.148,localhost,127.0.0.1}"
ALLOWED_ORIGINS="${ALLOWED_ORIGINS:-https://52.140.112.148,http://52.140.112.148}"
DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-5432}"
DB_NAME="${DB_NAME:-bmsicl}"
DB_SCHEMA="${DB_SCHEMA:-public}"
DB_USER="${DB_USER:-postgres}"
DB_PASSWORD="${DB_PASSWORD:-postgres}"

echo "=== 1/2 BMSICL API ==="
SKIP_REBOOT=1 sh "$DIR/backend-bmsicl-software/build-backend.sh"

echo "=== 2/2 BMSICL Frontend ==="
sh "$DIR/frontend/build-frontend.sh"

echo "=== Reboot API with env overrides ==="
sudo docker stop ba api || true
sudo docker rm -f ba api || true
sudo docker run -d --network=host \
  -e environment=PRODUCTION \
  -e debug=False \
  -e domain="${DOMAIN}" \
  -e domain_suffix="${DOMAIN_SUFFIX}" \
  -e allowed_hosts="${ALLOWED_HOSTS}" \
  -e allowed_origins="${ALLOWED_ORIGINS}" \
  -e db.host="${DB_HOST}" \
  -e db.port="${DB_PORT}" \
  -e db.name="${DB_NAME}" \
  -e db.schema_name="${DB_SCHEMA}" \
  -e db.user="${DB_USER}" \
  -e db.password="${DB_PASSWORD}" \
  --log-opt max-size=1000m \
  --name ba ba

echo "=== Both builds complete ==="
