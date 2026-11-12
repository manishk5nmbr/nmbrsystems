# AGENTS.md

High-level knowledge for AI agents and new developers working on **BMSICL software**
(HIOMS). For working rules, module-by-module architecture and gotchas see `CLAUDE.md`.

## What it is

Project monitoring for BMSICL (Bihar Medical Services & Infrastructure Corporation
Ltd) health-infrastructure works. Most of the product today is **report_gen**: it
imports district-wise Excel reports, maintains the project master (with audit and
activity logs), and produces abstract, interactive, scheme-wise and presentation
reports and dashboards.

Sister project: `../bmsicl-ets` (equipment procurement, `ets.nmbrsystems.com`). Both
share the same stack, conventions, deployment method and **production server**.

## Layout

```
bmsicl-software/
├── backend-bmsicl-software/   # Django 5.2 API (Python 3.13), project package `BMSICL`
│   ├── report_gen/            # main product: models, import/parse, reports, dashboards, audit
│   ├── authentication/        # custom User (AbstractUser + role), session login, team
│   ├── core_app/              # legacy GPMS app (small)
│   ├── egress_services/       # outbound email / slack / sms dispatch
│   ├── utility/               # BaseModel, logging, file storage, encryption, management commands
│   └── scripts/prod-reboot_ba.sh   # single definition of how the prod API container runs
├── frontend/                  # Angular 22 SPA (Node 24)
│   └── src/app/{layouts,shared,workspaces/{home,gpms-workspace,reports-workspace}}
├── deployment/                # deploy.md, host nginx config, server setup
├── deploy.sh                  # one-command deploy from your local machine
├── build-bmsicl.sh            # on-server build + reboot (API then UI)
├── report-gen/                # source Excel files, analysis notes, inspection tools
└── docs/                      # schema requirements, ER diagrams, data guides
```

## Backend

- **API routes** (`BMSICL/urls.py`, prefix `api`): `/api/app/report-gen/` (most
  endpoints), `/api/oauth/` (auth, team), `/api/app/core-app-urls/`, `/api/admin/`,
  `/api/health/` (django-health-check: db, cache, celery, redis, psutil).
- **Views are plain Django function views returning `JsonResponse`**, not DRF
  viewsets. Auth is session-cookie based (`withCredentials` on the frontend).
- **Roles** (`authentication.User.Role`): `SU`, `ADMIN`, `EDITOR` ("Engineer"), `READER`.
- **Celery + Redis**: the entrypoint runs `celery --app=BMSICL worker --beat` next to
  gunicorn, but no Celery app is defined (`BMSICL/__init__.py` is empty), so no worker
  actually runs. Redis runs on the host and is used by health checks.
- **Config**: `python-decouple` reads `BMSICL/.env`. The file is baked into the
  image and overridden by `-e` flags in `prod-reboot_ba.sh`.
- **Media**: `BMSICL_Media/` (mounted from the host in production).
- Useful commands: `seed_report_gen`, `import_district_wise --as-on YYYY-MM-DD --apply`,
  `capture_scheme_snapshot`, `createadmin`.

## Frontend

- `shared/api-origin.ts`: `API_ORIGIN` is `http://localhost:8000` under `ng serve`
  (port 4200) and empty (same-origin `/api/...`) in production.
- `workspaces/reports-workspace/` holds most screens (hub, ingest, projects, abstract,
  interactive, scheme dashboard, presentations, configuration).
- `shared/components/` is the reusable UI kit (data-table, btn, page-header, …).

## Local development

```bash
cd backend-bmsicl-software && python3.13 -m venv venv_3.13 && source venv_3.13/bin/activate
pip install -r requirements.txt
python manage.py migrate && python manage.py createadmin && python manage.py runserver   # :8000
python manage.py test --keepdb -v 3

cd frontend && nvm use 24 && npm install && npm start                                    # :4200
```

Redis is needed for Celery and health checks: `docker run -d -p 6379:6379 redis`.

## Deployment (summary)

Full guide: `deployment/deploy.md`.

- Run `bash deploy.sh` locally. It builds Angular on your machine, `git pull`s on
  the server, ships `dist`, and rebuilds and reboots the containers.
- Production: `https://hioms.nmbrsystems.com` (and the bare IP) on `52.140.112.148`,
  behind Cloudflare. Host nginx config: `deployment/nginx/conf.d/prod-django.conf`,
  which owns the `default_server` blocks.
- Containers (`--network=host`): `hioms-ba` API on `:3001` (gunicorn), `hioms-fd` UI on `:8080`.
- Migrations and `createadmin` run automatically in `django-entrypoint.sh` on start.
- **Shared server**: bmsicl-ets runs `ets-ba` `:3002` and `ets-fd` `:8081`, with
  `conf.d/prod-ets.conf` and DB `bmsicl_ets`. Don't reuse its ports or names. RAM
  (4 GB) is shared, and `sudo nginx -t` must pass before any reload.

## Rules of thumb

- Generate migration files; don't run migrations unless asked (see `CLAUDE.md`).
- Never commit real secrets into `BMSICL/.env`.
- User-facing dates are `DD/MM/YYYY` (`.cursor/rules/date-format.mdc`).
- Forms grow to fit their fields; no viewport-capped inner scrollers
  (`.cursor/rules/form-layout.mdc`).
- Pre-commit (`black`, `isort`) applies to `backend*`; direct commits to `main` /
  `main_prod` are blocked.
