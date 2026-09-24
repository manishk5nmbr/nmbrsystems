# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Notes for AI:
- JUST WRITE CODE, I WILL TEST.
- Don't run migrations, I will run. Only generate the migration files.


## Repository overview

Monorepo for **BMSICL GPMS** (Government Project Management System), a project-lifecycle tracker for public works (registration → BOQ → approvals → agreement → execution → billing → hindrances). Two independently-run apps:

```
bmsicl-software/
├── backend-bmsicl-software/   # Django 5.2 API (Python 3.13)
├── frontend/                  # Angular 22 SPA (Node 24)
├── deployment/                 # Nginx + deploy scripts (EC2/Azure VM)
└── docs/SCHEMA_REQUIREMENTS.md # target DB schema, derived from gpms-software.pdf
```

`docs/SCHEMA_REQUIREMENTS.md` is the source of truth for the intended GPMS data model (tables, workflow stages, `current_status` enum, validation rules) — read it before adding models or endpoints under `core_app/features/gpms/`.

## Commands

### Backend (`backend-bmsicl-software/`)

```bash
python3.13 -m venv venv_3.13 && source venv_3.13/bin/activate
pip install -r requirements.txt

python manage.py migrate
python manage.py createadmin      # custom command, seeds an admin user from ADMIN_USER_NAME/ADMIN_PASSWORD env
python manage.py runserver        # http://localhost:8000 locally (manage.py pins runserver.default_port="8000"; README's :3001 is the production gunicorn/Docker port, see Known gotchas)
```

Config is read from `BMSICL/.env` via `python-decouple` — copy/edit it before running anything (DB creds, `secret_token`, `aes_key`, email, AWS/Cloudinary keys). Never commit real secrets into it.

Run tests:
```bash
python manage.py test --keepdb -v 3                              # full suite
python manage.py test utility.tests.TestSlackNotifications --keepdb -v 3   # single test case (app.module.TestClass[.method])
```

Lint/format (pre-commit, configured at repo root, scoped to `^backend`):
```bash
pre-commit install     # from repo root, one-time
pre-commit run --all-files
```
Uses `black` and `isort` (Python 3.13 target). `no-commit-to-branch` blocks direct commits to `main`/`main_prod`.

Optional Celery/Redis (for `django_celery_beat` / health checks):
```bash
sudo docker run -d -p 6379:6379 --log-opt max-size=10m redis
chmod +x celery-start.sh celery-exit.sh
./celery-start.sh
```

API docs (DEV only, when `DEBUG=True` and `environment=DEV`): Swagger at `api/swagger/`, Django Debug Toolbar at `api/__debug__/`.

### Frontend (`frontend/`)

```bash
nvm use 24          # or use Node 24 directly; version pinned in .nvmrc
npm install
npm start           # ng serve, http://localhost:4200
npm run build        # ng build -> dist/
npm test             # ng test, runs the Vitest runner
```
No e2e framework is configured. Format with Prettier (`.prettierrc`: 100-char width, single quotes, Angular HTML parser).

## Architecture

### Backend: feature-sliced Django app, not classic per-app models

There are four Django apps (`authentication`, `core_app`, `egress_services`, `utility`), but almost all product logic lives under **`core_app/features/gpms/`**, sliced by GPMS domain rather than by Django app:

```
core_app/features/gpms/
├── masters/        # reference data: districts, blocks, assembly segments, contractors, departments, work names, main categories
├── projects/        # Project CRUD, project images, project lists (details/info/tracker)
├── pre_construction/ # estimations (BOQ upload), administrative approvals, DPR, NIT, LOA, agreement, technical sanction, work orders
├── execution/        # work start, BOQ items, progress updates/images, milestones
├── billing/          # bills, bill additions/deductions
├── field_ops/        # field reports, hindrance registers
├── workflow/         # views.py aggregating list/create endpoints across the pre_construction/execution/billing/field_ops stages
└── utils/            # shared mixins, view_helpers, project_utils used across all of the above
```

Each subpackage keeps its own `models.py`; `core_app/models.py` just imports them all so Django sees a single app's models. `core_app/urls.py` is the single flat URL table for every GPMS endpoint (`gpms/...`), importing view functions from `masters/views.py`, `projects/views.py`, and `workflow/views.py`. When adding a new GPMS resource: add the model to the right feature subpackage, add a migration, add a view function (see below), then wire it into `core_app/urls.py`.

The GPMS project lifecycle (`Project.current_status`, `BMSICL/constants.py::ProjectStatus`) drives which stage-detail table/endpoint is relevant next — see the `current_status` enum and the stage table in `docs/SCHEMA_REQUIREMENTS.md` for the full ordering (registration → BOQ → admin approval → DPR → NIT → LOA → agreement → TS → work order → work start → execution → billing).

**Model conventions** (`core_app/features/gpms/utils/mixins.py`):
- `ActiveModel` (extends `utility.models.BaseModel`): adds `is_active`, `created_date`/`updated_date`.
- `UserAuditModel`: adds `created_by` FK to `AUTH_USER_MODEL`.
- `SubmittableModel`: adds `status` (`draft`/`submitted`/...) + `submitted_at`, matching the draft→SAVE & SEND pattern used throughout the GPMS forms.

**View conventions — this backend does NOT use DRF viewsets/serializers for GPMS endpoints**, despite `djangorestframework` being installed and configured in `REST_FRAMEWORK`/`SIMPLE_JWT` settings. GPMS views are plain Django function views returning `JsonResponse`, using shared helpers from `core_app/features/gpms/utils/view_helpers.py`:
- `parse_request_body(request)` — JSON body or `request.POST` fallback.
- `parse_bool` / `parse_decimal` / `parse_int` / `parse_date_value` / `aware_datetime` — request field coercion.
- `serialize_datetime` / `serialize_date` / `serialize_decimal` / `base_timestamps` / `active_model_fields` — response serialization (each feature's views.py typically has local `_serialize_<model>()` helpers built on top of `active_model_fields`).
- `method_not_allowed()` — standard 405 JSON response.

`authentication/views.py` similarly uses plain Django (`JsonResponse`, session `login()`/`logout()`), not DRF, even though DRF/JWT settings exist in `settings.py` — auth is currently session/cookie based (`withCredentials: true` on the frontend), not JWT, despite `SIMPLE_JWT` being configured.

**Other backend apps:**
- `authentication`: custom `User(AbstractUser)` model (`AUTH_USER_MODEL = "authentication.User"`) with `role` (`ADMIN`/`USER`/`MANAGER`), `phone_number`, `profile_pic_s3_key`.
- `egress_services`: outbound notification dispatch — `channels/` (email/slack/sms), `dispatchers.py`, `messages/`, `notifications/`. Use this instead of calling `send_mail`/Slack directly from feature code where dispatch already exists here.
- `utility`: cross-cutting helpers — `BaseModel`/`BaseModelWithLinks`/`BaseAdmin` (`models.py`), custom DRF exception handler (`exception_handler.py`), S3/file uploads (`filebase_uploader.py`), encryption (`encryption.py`), logging setup (`logging/`), and management commands (`createadmin`, `backup-db-data`, `phone-number-check`).

### Frontend: workspace-based Angular app, standalone components + config-driven routes

```
frontend/src/app/
├── layouts/admin-layout/          # AdminLayoutComponent (top), internal-admin-layout (sidebar+content shell), navbar
├── shared/components/             # generic UI kit: btn, data-table, page-header, status-badge — reused across GPMS pages
└── workspaces/gpms-workspace/     # the GPMS product itself
    ├── gpms-config/navigation.config.ts   # GPMS_NAV_ITEMS (sidebar) and WORKFLOW_ACTIONS (status -> next action label), keyed off ProjectStatus
    ├── gpms-models/project.model.ts       # ProjectStatus union + STATUS_LABELS/STATUS_VARIANT maps — keep in sync with BMSICL/constants.py::ProjectStatus
    ├── gpms-pages/                        # route-level components (dashboard, projects/*, work-tracker, login, forgetPassword, placeholder)
    └── gpms-services/                     # AuthService, auth.guard, layout.service, project-mock.service
```

The app is structured as a "workspace" shell (`layouts/`) hosting product-specific "workspaces" (`workspaces/gpms-workspace/`); a future second product would add a sibling under `workspaces/`. Routing is two-tiered: `app.routes.ts` guards the whole authenticated shell with `authGuard` and mounts `INTERNAL_ADMIN_ROUTES` (`layouts/admin-layout/internal-admin-layout/internal-admin-layout.routes.ts`) inside it; `login` and `reset-password` are outside the guard. Sidebar nav (`GPMS_NAV_ITEMS`) and the internal routes list are maintained separately and must be kept in sync manually when adding a page.

Screens not yet implemented render `PlaceholderPageComponent` with a `data: { title, subtitle }` route config instead of a stub component — follow this pattern for new not-yet-built GPMS screens rather than adding empty components.

`AuthService` (`gpms-services/authService.service.ts`) posts to `/api/oauth/login|logout` with `withCredentials: true` and stores the returned user in `localStorage`; `auth.guard.ts` just checks `localStorage` for a user, it does not validate the session against the backend. `ProjectStatus` and `WORKFLOW_ACTIONS` mirror `BMSICL/constants.py::ProjectStatus` — when the backend workflow enum changes, update `gpms-models/project.model.ts` and `gpms-config/navigation.config.ts` too.

## Known gotchas

- **Local dev port is 8000, not 3001.** `manage.py` explicitly sets `runserver.default_port = "8000"`, and the PyCharm run config (`.run/backend-bmsicl-software.run.xml`) also targets port `8000`. Port `3001` only appears in production paths — the gunicorn bind in `django-entrypoint.sh` and `EXPOSE 3001` in the `dockerfile`. The root `README.md`/`SETUP.md` claim of "API runs at `http://localhost:3001`" is wrong for local `manage.py runserver` use; don't trust it when wiring up frontend API URLs. `AuthService.apiUrl` correctly points at `http://localhost:8000/api/oauth` for local dev — do not "fix" it to `:3001`.
