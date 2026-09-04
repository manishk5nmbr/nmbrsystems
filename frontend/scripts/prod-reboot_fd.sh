#!/bin/sh
# Reboot the BMSICL frontend container (image tag `fd`, nginx on :8080).

set -eu

echo "DEPLOYING BMSICL Frontend"

sudo docker stop fd || true
sudo docker rm -f fd || true

sudo docker run -d --network=host \
  --log-opt max-size=1000m \
  --name fd fd

echo "Frontend container started. Logs: sudo docker logs -f fd"
