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

Place SSL certs at `/etc/nginx/conf.d/ssl/certificate.crt` and `private.key`.
