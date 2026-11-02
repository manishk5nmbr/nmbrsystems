#!/bin/sh
# Reboot the BMSICL frontend container (image tag `fd`, nginx on :8080).

set -eu

echo "DEPLOYING BMSICL Frontend"

sudo docker stop fd || true
sudo docker rm -f fd || true

sudo docker run -d --network=host \
  --restart=unless-stopped \
  --memory=128m --memory-swap=128m \
  --log-opt max-size=50m --log-opt max-file=3 \
  --name fd fd

echo "Frontend container started. Logs: sudo docker logs -f fd"
