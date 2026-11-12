#!/usr/bin/env bash
#
# deploy.sh — One-shot deploy run from your LOCAL machine.
#
#   1. Builds the Angular frontend locally (no Docker build of Angular on the server).
#   2. Pushes backend source + scripts to the server via `git pull` on the server.
#   3. Ships the compiled frontend dist to the server (rsync, scp fallback).
#   4. On the server: builds + reboots the API container (hioms-ba), then builds the
#      slim frontend image from the pre-built dist (Dockerfile.prebuilt) and
#      reboots the frontend container (hioms-fd).
#   5. Smoke-tests the public URL.
#
# Everything runs in the FOREGROUND and streams its output to this terminal —
# npm install/build, the remote git pull, docker builds and container reboots.
# Nothing is hidden or backgrounded; remote commands get a real TTY so docker
# output and any sudo password prompt appear live.
#
# Usage:
#   bash deploy.sh                 # full deploy
#   bash deploy.sh --skip-frontend # backend only
#   bash deploy.sh --skip-backend  # frontend only
#   bash deploy.sh --skip-build    # reuse existing local dist/, don't rebuild
#   bash deploy.sh --skip-git      # don't git-pull on the server (frontend-only tweak)
#
# Override any default by exporting it first, e.g.:
#   SSH_KEY=~/.ssh/other.pem bash deploy.sh
#   CLEAN_INSTALL=1 bash deploy.sh   # force a clean `npm ci`
#
set -euo pipefail

# ----------------------------------------------------------------------------
# Config (override via environment)
# ----------------------------------------------------------------------------
SSH_HOST="${SSH_HOST:-biharservers@52.140.112.148}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/biharservers.pem}"
SSH_BRANCH="${SSH_BRANCH:-}"                       # optional: checkout this branch on server before pull
REMOTE_REPO="${REMOTE_REPO:-bmsicl-software}"      # repo dir on the server (relative to \$HOME)
HEALTH_URL="${HEALTH_URL:-https://hioms.nmbrsystems.com}"

# Local paths (resolved relative to this script, so it runs from anywhere)
DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
FRONTEND_DIR="$DIR/frontend"
DIST_SUBPATH="dist/bmsicl-frontend/browser"        # Angular output (see angular.json)
LOCAL_DIST="$FRONTEND_DIR/$DIST_SUBPATH"
REMOTE_DIST="$REMOTE_REPO/frontend/$DIST_SUBPATH"

# Flags
SKIP_BUILD=0; SKIP_FRONTEND=0; SKIP_BACKEND=0; SKIP_GIT=0
for arg in "$@"; do
  case "$arg" in
    --skip-build)    SKIP_BUILD=1 ;;
    --skip-frontend) SKIP_FRONTEND=1 ;;
    --skip-backend)  SKIP_BACKEND=1 ;;
    --skip-git)      SKIP_GIT=1 ;;
    -h|--help)       sed -n '2,27p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

# Base ssh command. -t forces a TTY on the remote so docker build output streams
# line-by-line and sudo can prompt for a password interactively.
SSH="ssh -t -i $SSH_KEY $SSH_HOST"

log()  { printf '\n\033[1;36m== %s ==\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m%s\033[0m\n' "$*"; }
die()  { printf '\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }
run()  { printf '\033[2m$ %s\033[0m\n' "$*"; "$@"; }   # echo a command, then run it in the foreground

# ----------------------------------------------------------------------------
# 0. Pre-flight
# ----------------------------------------------------------------------------
log "Pre-flight checks"
command -v ssh >/dev/null  || die "ssh not found"
command -v scp >/dev/null  || die "scp not found"
[ -f "$SSH_KEY" ]          || die "SSH key not found: $SSH_KEY"

if [ "$SKIP_FRONTEND" -eq 0 ] && [ "$SKIP_BUILD" -eq 0 ]; then
  command -v npm >/dev/null || die "npm not found (needed to build the frontend locally)"
fi

echo "Checking SSH connectivity to $SSH_HOST ..."
ssh -o ConnectTimeout=10 -i "$SSH_KEY" "$SSH_HOST" "echo '  remote host reachable: '\$(hostname)" \
  || die "Cannot SSH to $SSH_HOST with key $SSH_KEY"
ok "SSH reachable."

# ----------------------------------------------------------------------------
# 1. Build the frontend locally (all output streamed to this terminal)
# ----------------------------------------------------------------------------
if [ "$SKIP_FRONTEND" -eq 0 ] && [ "$SKIP_BUILD" -eq 0 ]; then
  log "Building frontend locally"
  # Switch to the Node version in frontend/.nvmrc, but only if the current one
  # doesn't already match. nvm.sh breaks under `set -u`/`set -e`, so relax them
  # just while nvm runs, and pass the version explicitly (no cwd lookup).
  if [ -f "$FRONTEND_DIR/.nvmrc" ]; then
    WANT_NODE="$(tr -d '[:space:]' < "$FRONTEND_DIR/.nvmrc")"
    HAVE_NODE="$(node -v 2>/dev/null | sed 's/^v//' || true)"
    case "$HAVE_NODE" in
      "$WANT_NODE"|"$WANT_NODE".*)
        echo ">> Node $HAVE_NODE already matches .nvmrc ($WANT_NODE)" ;;
      *)
        NVM_SH="${NVM_DIR:-$HOME/.nvm}/nvm.sh"
        if [ -s "$NVM_SH" ]; then
          echo ">> switching Node to $WANT_NODE via nvm (current: ${HAVE_NODE:-none})"
          set +eu
          # shellcheck disable=SC1090
          . "$NVM_SH"
          nvm use "$WANT_NODE"
          NVM_RC=$?
          set -eu
          [ "$NVM_RC" -eq 0 ] || die "nvm use $WANT_NODE failed (try: nvm install $WANT_NODE)"
        else
          echo "WARNING: Node ${HAVE_NODE:-none} != .nvmrc ($WANT_NODE) and nvm not found; continuing."
        fi ;;
    esac
  fi
  echo ">> node $(node -v 2>/dev/null)   npm $(npm -v 2>/dev/null)"

  cd "$FRONTEND_DIR"
  # Install deps. `npm ci` wipes node_modules and reinstalls the whole tree —
  # slow but verbose here. Only do a full ci when forced (CLEAN_INSTALL=1) or
  # when node_modules is missing; otherwise an incremental `npm install`.
  if [ "${CLEAN_INSTALL:-0}" = "1" ] || [ ! -d node_modules ]; then
    echo ">> clean install (npm ci) — this can take a few minutes, output below:"
    run npm ci --no-audit --no-fund --progress=true --foreground-scripts
  else
    echo ">> node_modules present — incremental npm install (CLEAN_INSTALL=1 forces npm ci)"
    run npm install --no-audit --no-fund --progress=true --foreground-scripts
  fi
  run npm run build
  cd "$DIR"

  [ -d "$LOCAL_DIST" ] || die "Build did not produce $LOCAL_DIST"
  ok "Frontend built -> $LOCAL_DIST"
elif [ "$SKIP_FRONTEND" -eq 0 ]; then
  log "Skipping build (--skip-build) — reusing existing $LOCAL_DIST"
  [ -d "$LOCAL_DIST" ] || die "No existing dist at $LOCAL_DIST; drop --skip-build"
fi

# ----------------------------------------------------------------------------
# 2. Update backend source on the server (git pull) — streamed over a TTY
# ----------------------------------------------------------------------------
if [ "$SKIP_GIT" -eq 0 ]; then
  log "Updating server repo ($REMOTE_REPO) via git"
  run $SSH "set -e; cd '$REMOTE_REPO'; \
        ${SSH_BRANCH:+echo '>> git checkout $SSH_BRANCH'; git checkout '$SSH_BRANCH';} \
        echo '>> git pull'; git pull"
  ok "Server repo updated."
else
  log "Skipping server git pull (--skip-git)"
fi

# ----------------------------------------------------------------------------
# 3. Ship the compiled frontend dist to the server (progress shown)
# ----------------------------------------------------------------------------
if [ "$SKIP_FRONTEND" -eq 0 ]; then
  log "Shipping frontend dist to server"
  run $SSH "mkdir -p '$REMOTE_DIST'"
  if command -v rsync >/dev/null && ssh -i "$SSH_KEY" "$SSH_HOST" 'command -v rsync >/dev/null'; then
    run rsync -avz --delete --progress -e "ssh -i $SSH_KEY" \
      "$LOCAL_DIST/" "$SSH_HOST:$REMOTE_DIST/"
    ok "dist synced with rsync."
  else
    echo "rsync unavailable on one side — falling back to scp (clean + copy)."
    run $SSH "rm -rf '$REMOTE_DIST'/* && mkdir -p '$REMOTE_DIST'"
    run scp -v -i "$SSH_KEY" -r "$LOCAL_DIST/." "$SSH_HOST:$REMOTE_DIST/"
    ok "dist copied with scp."
  fi
fi

# ----------------------------------------------------------------------------
# 4a. Backend deploy on the server (build hioms-ba + reboot) — streamed over a TTY
# ----------------------------------------------------------------------------
if [ "$SKIP_BACKEND" -eq 0 ]; then
  log "Backend deploy on server (build + reboot hioms-ba)"
  run $SSH "set -e; cd '$REMOTE_REPO'; sh backend-bmsicl-software/build-backend.sh"
  ok "Backend deployed."
else
  log "Skipping backend (--skip-backend)"
fi

# ----------------------------------------------------------------------------
# 4b. Frontend deploy on the server (build slim image + reboot hioms-fd) — streamed
# ----------------------------------------------------------------------------
if [ "$SKIP_FRONTEND" -eq 0 ]; then
  log "Frontend deploy on server (build hioms-fd from pre-built dist + reboot)"
  run $SSH "set -e; cd '$REMOTE_REPO/frontend'; \
        echo '>> docker build -f Dockerfile.prebuilt -t hioms-fd - (context: tar of nginx.conf + dist)'; \
        tar -c Dockerfile.prebuilt nginx.conf '$DIST_SUBPATH' | sudo docker build -f Dockerfile.prebuilt -t hioms-fd -; \
        echo '>> reboot hioms-fd'; \
        sudo sh scripts/prod-reboot_fd.sh; \
        echo '>> remove dangling images'; \
        sudo docker image prune -f"
  ok "Frontend deployed."
else
  log "Skipping frontend (--skip-frontend)"
fi

# ----------------------------------------------------------------------------
# 5. Smoke test
# ----------------------------------------------------------------------------
log "Smoke test: $HEALTH_URL"
if command -v curl >/dev/null; then
  code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 15 "$HEALTH_URL" || echo 000)"
  echo "GET $HEALTH_URL -> HTTP $code"
  case "$code" in
    2*|3*) ok "Site responding." ;;
    *)     echo "WARNING: unexpected status $code — check 'sudo docker logs -f hioms-fd' / 'hioms-ba' on the server." ;;
  esac
else
  echo "curl not found locally — skipping smoke test."
fi

log "Done."
ok "Deploy complete."
