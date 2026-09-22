#!/bin/sh
# Reboot the BMSICL API container (image tag `ba`).
# BMSICL/.env is baked into the image; these -e flags override it for production.

set -eu

# Host media root — survives docker rm/rebuild. Do not put under the git tree.
MEDIA_HOST_DIR="${MEDIA_HOST_DIR:-/home/biharservers/media_bmsicl_DO_NOT_DELETE}"
MEDIA_CONTAINER_DIR="${MEDIA_CONTAINER_DIR:-/app/BMSICL_Media}"

echo "DEPLOYING BMSICL API"

sudo mkdir -p "${MEDIA_HOST_DIR}"

sudo docker stop ba || true
sudo docker rm -f ba || true
sudo docker stop api || true
sudo docker rm -f api || true

sudo docker run -d --network=host \
  -v "${MEDIA_HOST_DIR}:${MEDIA_CONTAINER_DIR}" \
  -e environment=PRODUCTION \
  -e debug=False \
  -e domain="${DOMAIN:-https://52.140.112.148}" \
  -e domain_suffix="${DOMAIN_SUFFIX:-52.140.112.148}" \
  -e allowed_hosts="${ALLOWED_HOSTS:-52.140.112.148,localhost,127.0.0.1}" \
  -e allowed_origins="${ALLOWED_ORIGINS:-https://52.140.112.148,http://52.140.112.148}" \
  -e media_root=BMSICL_Media \
  --log-opt max-size=1000m \
  --name ba ba

echo "API container started. Logs: sudo docker logs -f ba"
echo "Media persisted at host ${MEDIA_HOST_DIR} -> container ${MEDIA_CONTAINER_DIR}"
