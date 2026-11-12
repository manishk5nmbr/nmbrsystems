#!/bin/sh
# Reboot the BMSICL HIOMS API container (image + container `hioms-ba`).
# This is the single definition of how `hioms-ba` runs in production; build-bmsicl.sh
# and deploy.sh both call it. BMSICL/.env is baked into the image; these -e flags
# override it. Override any default by exporting it first.

set -eu

# Public hostname (used in emailed links) + accepted hosts/origins.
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
MEDIA_CONTAINER_DIR="${MEDIA_CONTAINER_DIR:-/app/BMSICL_Media}"

# Resource limits for a 2 vCPU / 4 GB server. Postgres, Redis and nginx share the
# host, so the API is capped: if it runs away it gets OOM-killed and restarted,
# instead of the kernel killing Postgres. --restart brings it back after reboots too.
BA_MEMORY="${BA_MEMORY:-2g}"
BA_CPUS="${BA_CPUS:-1.8}"
GUNICORN_WORKERS="${GUNICORN_WORKERS:-2}"
GUNICORN_THREADS="${GUNICORN_THREADS:-4}"
CELERY_CONCURRENCY="${CELERY_CONCURRENCY:-1}"

echo "DEPLOYING BMSICL API (memory=${BA_MEMORY} cpus=${BA_CPUS} workers=${GUNICORN_WORKERS}x${GUNICORN_THREADS} celery=${CELERY_CONCURRENCY})"

sudo mkdir -p "${MEDIA_HOST_DIR}"

sudo docker stop hioms-ba || true
sudo docker rm -f hioms-ba || true

sudo docker run -d --network=host \
  --restart=unless-stopped \
  --memory="${BA_MEMORY}" --memory-swap="${BA_MEMORY}" \
  --cpus="${BA_CPUS}" \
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
  -e GUNICORN_WORKERS="${GUNICORN_WORKERS}" \
  -e GUNICORN_THREADS="${GUNICORN_THREADS}" \
  -e CELERY_CONCURRENCY="${CELERY_CONCURRENCY}" \
  --log-opt max-size=200m --log-opt max-file=3 \
  --name hioms-ba hioms-ba

echo "API container started. Logs: sudo docker logs -f hioms-ba"
echo "Media persisted at host ${MEDIA_HOST_DIR} -> container ${MEDIA_CONTAINER_DIR}"
