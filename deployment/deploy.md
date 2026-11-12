# Deployment

## One-command deploy from your local machine (recommended)

`deploy.sh` (repo root) builds the frontend **on your laptop**, ships the compiled
bundle to the server, then deploys backend + frontend. The server no longer compiles
Angular — it only builds a slim nginx image around the pre-built `dist`.

```bash
# from the repo root on your LOCAL machine
bash deploy.sh                 # full: build FE locally -> ship -> deploy BE + FE
bash deploy.sh --skip-backend  # frontend only
bash deploy.sh --skip-frontend # backend only
bash deploy.sh --skip-build    # reuse the dist you already built
```

What it does:

1. Builds `frontend/` locally with `npm ci && npm run build` → `frontend/dist/bmsicl-frontend/browser`.
   Use Node 24 locally (`frontend/.nvmrc`) to match the old Docker build.
2. `git pull` on the server (updates backend source + the deploy scripts).
3. Ships the compiled `dist` to the server with `rsync` (falls back to `scp`).
4. Server builds + reboots the API container (`hioms-ba`) via `backend-bmsicl-software/build-backend.sh`.
5. Server builds the frontend image from `frontend/Dockerfile.prebuilt` (just copies the
   uploaded `dist` into nginx — no node, no npm) and reboots the `hioms-fd` container.
6. Smoke-tests `HEALTH_URL`.

Config via env vars (defaults in the script): `SSH_HOST`, `SSH_KEY`, `SSH_BRANCH`,
`REMOTE_REPO`, `HEALTH_URL`. Example:

```bash
SSH_BRANCH=main bash deploy.sh
```

> Note: `frontend/Dockerfile.prebuilt` must be committed and pushed so the server's
> `git pull` picks it up. `frontend/.dockerignore` excludes `dist`, and the server's
> legacy Docker builder ignores per-Dockerfile ignore files, so the image is built from
> a tar of exactly `Dockerfile.prebuilt`, `nginx.conf` and the dist:
> `tar -c Dockerfile.prebuilt nginx.conf dist/bmsicl-frontend/browser | sudo docker build -f Dockerfile.prebuilt -t hioms-fd -`

The nginx proxy, TLS, domain, and `hioms-ba`/`hioms-fd` containers are unchanged from the manual
flow below — `deploy.sh` just automates it with the frontend built locally.

## Resource limits (2 vCPU / 4 GB server)

`backend-bmsicl-software/scripts/prod-reboot_ba.sh` is the single definition of how
`hioms-ba` runs (env, limits). `build-bmsicl.sh` and `deploy.sh` both go through it.

| Setting | Default | Env override |
|---|---|---|
| `hioms-ba` memory cap (no swap) | 2g | `BA_MEMORY` |
| `hioms-ba` CPU cap | 1.8 | `BA_CPUS` |
| gunicorn workers × threads | 2 × 4 | `GUNICORN_WORKERS`, `GUNICORN_THREADS` |
| gunicorn worker recycle | every 500 (+0-100) requests | `GUNICORN_MAX_REQUESTS` |
| celery child processes | 1 (recycled after 100 tasks or 300 MB) | `CELERY_CONCURRENCY` |
| `hioms-fd` memory cap | 128m | — |

Both containers use `--restart=unless-stopped`, so they come back after a server
reboot or an OOM kill. The API image builds at low CPU/IO priority, and dangling
images are pruned after each deploy. New Relic only wraps gunicorn when
`NEW_RELIC_LICENSE_KEY` or `NEW_RELIC_CONFIG_FILE` is set.

## Image builds are cached

The Dockerfiles order layers so a normal deploy only copies the app source. OS packages
and Python/npm dependencies are rebuilt only when the Dockerfile or `requirements.txt` /
`package.json` change, and then reuse downloaded packages from a BuildKit cache mount.
This needs BuildKit on the server (`sudo apt-get install -y docker-buildx`); the build
scripts stop with that hint if it is missing. `docker system prune` / `docker builder prune`
clear that cache, so the next build after them is a full one.

## Shared server: bmsicl-ets

`bmsicl-ets` (`https://ets.nmbrsystems.com`) runs on the same server with the same
deployment method. Its containers are `ets-ba` (`:3002`) and `ets-fd` (`:8081`), its
nginx vhost is `/etc/nginx/conf.d/prod-ets.conf`, and its database is `bmsicl_ets`.
Full details: `bmsicl-ets/deployment/deploy.md`.

When changing this repo's deployment, keep in mind:
- Do not reuse ports 3002/8081 or container names `ets-ba`/`ets-fd`.
- `prod-django.conf` keeps the `default_server` blocks. Run `sudo nginx -t` before
  every reload; a broken config takes both sites down.
- The 4 GB of RAM is shared: `hioms-ba` 2g + `ets-ba` 1g + both UIs 256m, plus Postgres,
  Redis and nginx. Lower `BA_MEMORY` if the host runs short.
- `local-cleaner.sh` runs `docker system prune`, which also removes stopped ETS containers.
- Don't set `SESSION_COOKIE_DOMAIN` to `.nmbrsystems.com`; host-only cookies keep the
  two logins separate.

## Manual flow (on the server)

> ssh -i ~/.ssh/biharservers.pem -t biharservers@52.140.112.148
> cd bmsicl-software
> sh local-cleaner.sh
> change branch
> sh build-bmsicl.sh


Host nginx (80/443) terminates TLS and proxies:

- `/api/` and `/static/` → API container on `:3001` (`hioms-ba`)
- `/` → frontend container on `:8080` (`hioms-fd`)

Both containers use `--network=host`.

## On the server

Postgres and Redis must already be running on the host. Confirm `backend-bmsicl-software/BMSICL/.env` has production DB credentials before the first API build (that file is copied into the image).

```bash
git pull
bash build-bmsicl.sh
```

That builds and reboots API first, then frontend.

Individual services:

```bash
bash backend-bmsicl-software/build-backend.sh
bash frontend/build-frontend.sh
```

Rebuild only (no reboot):

```bash
sudo docker build -t hioms-ba backend-bmsicl-software
sudo docker build -t hioms-fd frontend
```

Reboot only (existing images):

```bash
sudo bash backend-bmsicl-software/scripts/prod-reboot_ba.sh
sudo bash frontend/scripts/prod-reboot_fd.sh
```

Copy `deployment/nginx/conf.d/prod-django.conf` onto the host nginx `conf.d` (and SSL files next to it), then:

```bash
sudo nginx -t && sudo service nginx restart
```

`/api/` proxy timeouts are 600s so large Excel ingest does not 504. After changing `django-entrypoint.sh` gunicorn `--timeout`, rebuild/reboot the API container too (`bash backend-bmsicl-software/build-backend.sh` or `sudo bash backend-bmsicl-software/scripts/prod-reboot_ba.sh`).

## First-time machine

```bash
sudo apt update
sudo apt -y install nginx docker.io postgresql postgresql-contrib
sudo ufw allow 'Nginx HTTPS'

sudo systemctl start postgresql
sudo systemctl enable postgresql
sudo -u postgres psql -c "CREATE DATABASE bmsicl;"
# set postgres password to match BMSICL/.env

sudo docker run -d --network=host --log-opt max-size=10m --name redis redis
```

Place SSL certs at `/etc/nginx/conf.d/ssl/certificate.crt` and `private.key` (IP vhost), and
`deployment/nginx/nmbrsystems-ssl/*` at `/etc/nginx/conf.d/nmbrsystems-ssl/` (domain vhost).

## Domain: hioms.nmbrsystems.com

The app is served at both `https://52.140.112.148` (old, still works) and `https://hioms.nmbrsystems.com`.

- DNS is on Cloudflare (`nmbrsystems.com` NS = `*.ns.cloudflare.com`). Record: `A hioms → 52.140.112.148`, **Proxied**.
- Cloudflare SSL/TLS mode must be **Full (strict)**. The origin cert is a Cloudflare Origin Certificate
  (`*.nmbrsystems.com`, `nmbrsystems.com`, valid to 2041-10-01). Browsers only trust it via the Cloudflare proxy,
  so grey-clouding (DNS only) the record will cause certificate errors.
- nginx: `prod-django.conf` has a separate `server_name hioms.nmbrsystems.com` block on 443 using
  `/etc/nginx/conf.d/nmbrsystems-ssl/{certificate.crt,private.key}`, plus a port 80 → https 301 redirect.
  The IP blocks (`default_server`) are unchanged.
- Django: `hioms.nmbrsystems.com` added to `allowed_hosts` / `allowed_origins` in `build-bmsicl.sh`
  (without it Django returns 400 `DisallowedHost`). `DOMAIN` now points at `https://hioms.nmbrsystems.com`,
  so emailed login / reset-password links use the domain.

### Change log — 2026-10-05

Repo:
- `deployment/nginx/nmbrsystems-ssl/certificate.crt`, `private.key` — new Cloudflare Origin cert + key.
- `deployment/nginx/conf.d/prod-django.conf` — added hioms.nmbrsystems.com 80 (redirect) and 443 server blocks.
- `build-bmsicl.sh` — `DOMAIN`, `DOMAIN_SUFFIX`, `ALLOWED_HOSTS`, `ALLOWED_ORIGINS` defaults include the domain.

Server (`52.140.112.148`):
- Backed up live conf to `/home/biharservers/prod-django.conf.bak-20261005`.
- Installed cert to `/etc/nginx/conf.d/nmbrsystems-ssl/` (root:root, key `600`).
- Replaced `/etc/nginx/conf.d/prod-django.conf` with the repo version, `nginx -t` OK, `systemctl reload nginx`.
- Recreated the `ba` container from the existing image (no rebuild) with the new `domain`, `domain_suffix`,
  `allowed_hosts`, `allowed_origins` env; all other env, media volume and log options carried over.
  The next `sh build-bmsicl.sh` produces the same env from the updated script.
- Verified on the box: both hosts return UI 200 / API 302 over 443, SNI serves the nmbrsystems cert,
  `http://hioms.nmbrsystems.com/*` → 301 to https.

Rollback: `sudo cp ~/prod-django.conf.bak-20261005 /etc/nginx/conf.d/prod-django.conf && sudo nginx -t && sudo systemctl reload nginx`.
