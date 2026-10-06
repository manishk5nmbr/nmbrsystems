#!/bin/sh
# Build + reboot BMSICL API, then frontend, in that order.
# Docker -e flags override BMSICL/.env inside the API image.
# Override any default by exporting it first, e.g. DB_PASSWORD=secret sh build-bmsicl.sh
# Run from anywhere:  sh build-bmsicl.sh

set -eu

DIR="$(cd -- "$(dirname -- "$0")" && pwd)"

# Host env (or these defaults) override BMSICL/.env baked into the API image.
# DOMAIN is used in emailed links (login / reset-password), so it points at the public hostname.
# The raw IP stays in ALLOWED_HOSTS/ORIGINS so https://52.140.112.148 keeps working.
DOMAIN="${DOMAIN:-https://hioms.nmbrsystems.com}"
DOMAIN_SUFFIX="${DOMAIN_SUFFIX:-hioms.nmbrsystems.com}"
ALLOWED_HOSTS="${ALLOWED_HOSTS:-hioms.nmbrsystems.com,52.140.112.148,localhost,127.0.0.1}"
ALLOWED_ORIGINS="${ALLOWED_ORIGINS:-https://hioms.nmbrsystems.com,https://52.140.112.148,http://52.140.112.148}"
DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-5432}"
DB_NAME="${DB_NAME:-bmsicl}"
DB_SCHEMA="${DB_SCHEMA:-public}"
DB_USER="${DB_USER:-postgres}"
DB_PASSWORD="${DB_PASSWORD:-postgres}"

# Host media root — survives docker rm/rebuild. Do not put under the git tree.
MEDIA_HOST_DIR="${MEDIA_HOST_DIR:-/home/biharservers/media_bmsicl_DO_NOT_DELETE}"
# Inside the image BASE_DIR is /app and media_root defaults to BMSICL_Media.
MEDIA_CONTAINER_DIR="${MEDIA_CONTAINER_DIR:-/app/BMSICL_Media}"

echo "=== 1/2 BMSICL API ==="
SKIP_REBOOT=1 sh "$DIR/backend-bmsicl-software/build-backend.sh"

echo "=== 2/2 BMSICL Frontend ==="
sh "$DIR/frontend/build-frontend.sh"

echo "=== Ensure persistent media folder on host ==="
sudo mkdir -p "${MEDIA_HOST_DIR}"

echo "=== Reboot API with env overrides ==="
sudo docker stop ba api || true
sudo docker rm -f ba api || true
sudo docker run -d --network=host \
  -v "${MEDIA_HOST_DIR}:${MEDIA_CONTAINER_DIR}" \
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
  -e media_root=BMSICL_Media \
  --log-opt max-size=1000m \
  --name ba ba

echo "=== Both builds complete ==="
echo "Media persisted at host ${MEDIA_HOST_DIR} -> container ${MEDIA_CONTAINER_DIR}"
