#!/bin/sh
# Build the API image, then reboot the running container.
# Run from this directory:  sh ./build-backend.sh

set -eu

DIR="$(cd -- "$(dirname -- "$0")" && pwd)"

echo "BUILD STEP - BMSICL API"

# Lower CPU/IO priority so the live site stays responsive on the 2 vCPU server
# while the image builds.
sudo nice -n 10 ionice -c 3 docker build -t ba "$DIR"

echo "Build successful. Triggering Reboot..."

if [ "${SKIP_REBOOT:-0}" = "1" ]; then
  echo "SKIP_REBOOT=1 — container will be started by the caller."
else
  sudo -E sh "$DIR/scripts/prod-reboot_ba.sh"
fi

# Each rebuild leaves the previous `ba` image dangling; remove it to free disk.
sudo docker image prune -f
