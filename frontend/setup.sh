#!/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FRONTEND="$ROOT/frontend"
TEMP="$ROOT/.frontend-scaffold"

export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
# shellcheck source=/dev/null
[ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh"

nvm use 24
# Cursor/IDE shells may put a bundled Node earlier on PATH than nvm.
export PATH="$NVM_DIR/versions/node/$(nvm version | tr -d v)/bin:$PATH"
node -v

if [ -f "$FRONTEND/package.json" ]; then
  echo "frontend/package.json already exists — skipping scaffold."
  exit 0
fi

rm -rf "$TEMP"
npx -y @angular/cli@latest new bmsicl-frontend \
  --directory "$TEMP" \
  --routing \
  --style=scss \
  --skip-git \
  --defaults

shopt -s dotglob
mv "$TEMP"/* "$FRONTEND"/
rmdir "$TEMP"

cd "$FRONTEND"
npm install
echo "Frontend scaffolded. Run: cd frontend && npm start"
