# Deployment

### 
> ssh -i ~/.ssh/biharservers.pem -t biharservers@52.140.112.148
> cd bmsicl-software
> sh local-cleaner.sh
> change branch
> sh build-bmsicl.sh


Host nginx (80/443) terminates TLS and proxies:

- `/api/` and `/static/` → API container on `:3001` (`ba`)
- `/` → frontend container on `:8080` (`fd`)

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
sudo docker build -t ba backend-bmsicl-software
sudo docker build -t fd frontend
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
