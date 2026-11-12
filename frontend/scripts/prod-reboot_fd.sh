#!/bin/sh
# Reboot the BMSICL HIOMS frontend container (image + container `hioms-fd`, nginx on :8080).

set -eu

echo "DEPLOYING BMSICL Frontend"

sudo docker stop hioms-fd || true
sudo docker rm -f hioms-fd || true

sudo docker run -d --network=host \
  --restart=unless-stopped \
  --memory=128m --memory-swap=128m \
  --log-opt max-size=50m --log-opt max-file=3 \
  --name hioms-fd hioms-fd

echo "Frontend container started. Logs: sudo docker logs -f hioms-fd"
