#!/bin/sh
# Build the dashboard image, then reboot the running container.
# Run from this directory:  sh ./build-frontend.sh

set -eu

DIR="$(cd -- "$(dirname -- "$0")" && pwd)"

echo "BUILD STEP - BMSICL Frontend"

sudo docker build -t fd "$DIR" && \

echo "Build successful. Triggering Reboot..."

sudo sh "$DIR/scripts/prod-reboot_fd.sh"
