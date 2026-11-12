#!/bin/sh
# Build the dashboard image, then reboot the running container.
# Run from this directory:  sh ./build-frontend.sh

set -eu

DIR="$(cd -- "$(dirname -- "$0")" && pwd)"

# The Dockerfile uses BuildKit cache mounts so dependencies are not reinstalled
# on every deploy. BuildKit ships in the docker-buildx package.
sudo docker buildx version >/dev/null 2>&1 || {
  echo "ERROR: BuildKit not installed. Run once: sudo apt-get install -y docker-buildx" >&2
  exit 1
}

echo "BUILD STEP - BMSICL Frontend"

sudo docker build -t hioms-fd "$DIR" && \

echo "Build successful. Triggering Reboot..."

sudo sh "$DIR/scripts/prod-reboot_fd.sh"
