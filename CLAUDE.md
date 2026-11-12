# CLAUDE.md
This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.
High-level overview and deployment summary: `AGENTS.md`.

Notes for AI:
- JUST WRITE CODE, I WILL TEST.
- Don't run migrations, I will run. Only generate the migration files.

## Repository overview
Monorepo for **BMSICL HIOMS**, the project monitoring and reporting software for BMSICL health-infrastructure works. Nearly all product logic is in the Django app **`report_gen`**: district-wise Excel import, the Project Master register with per-project lifecycle stages, audit/activity logs, and reports (abstract, interactive Excel, scheme dashboard, PowerPoint presentations).

```
bmsicl-software/
├── backend-bmsicl-software/   # Django 5.2 API (Python 3.13), settings package `BMSICL`
├── frontend/                  # Angular 22 SPA (Node 24)
├── deployment/                # host nginx config, deploy.md, server setup
├── deploy.sh                  # local build + deploy (see deployment/deploy.md)
├── report-gen/                # source Excel, analysis notes, tools — NOT the Django app
└── docs/                      # schema spreadsheets, ER diagrams, data update guide
```

Schema references: `report_gen/schema_models.py` (lifecycle tables from `docs/Data Details.xlsx`), `docs/report_gen-schema.xlsx`, `docs/report_gen-er-diagram.*`, `docs/FULL_DATA_UPDATE_GUIDE.md`. **`docs/SCHEMA_REQUIREMENTS.md` is stale**; it describes a deleted GPMS schema.

## Commands
### Backend (`backend-bmsicl-software/`)
```bash
python3.13 -m venv venv_3.13 && source venv_3.13/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createadmin      # seeds an admin user from admin.* env keys
python manage.py runserver        # http://localhost:8000 (see Known gotchas)
python manage.py seed_report_gen  # districts, schemes, facility types, official Vidhan Sabha/block names
python manage.py import_district_wise <file.xlsx> --as-on YYYY-MM-DD --apply
python manage.py capture_scheme_snapshot
```
Config is read from `BMSICL/.env` via `python-decouple` (DB creds, `secret_token`, `aes_key`, email, AWS keys). Never commit real secrets into it.

Run tests:
```bash
python manage.py test --keepdb -v 3                                        # full suite
python manage.py test report_gen.test_preset_sharing --keepdb -v 3         # one module
python manage.py test report_gen.tests.DistrictImportTests --keepdb -v 3   # one class
```
Tests live in `report_gen/tests.py` (large) plus flat `report_gen/test_<topic>.py` files, and `authentication/tests.py`.

Lint/format (pre-commit, repo root, scoped to `^backend`): `pre-commit install`, `pre-commit run --all-files`. Uses `black` and `isort`. `no-commit-to-branch` blocks direct commits to `main`/`main_prod`.

API docs (DEV only, `DEBUG=True` and `environment=DEV`): Swagger at `api/swagger/`, Debug Toolbar at `api/__debug__/`.

### Frontend (`frontend/`)
```bash
nvm use 24          # pinned in .nvmrc
npm install
npm start           # ng serve, http://localhost:4200
npm run build       # -> dist/bmsicl-frontend/browser
npm test            # Vitest
```
No e2e framework. Prettier: 100-char width, single quotes, Angular HTML parser.

## Architecture
### Backend
Apps: `report_gen` (the product), `authentication`, `utility`, `egress_services`, and `core_app` (now empty except `view_helpers.py`).

**URLs** (`BMSICL/urls.py`, `base_prefix = "api"`): `api/app/report-gen/` → `report_gen/urls.py` (one flat list, namespace `report_gen`), `api/oauth/` → authentication, `api/admin/`, `api/health/` (django-health-check), `api/app/core-app-urls/` (empty). In `report_gen/urls.py`, `column-layouts/users/` must stay before the `<code>` routes.

**report_gen modules:**
- `models.py`: core `rg_*` tables and enums (`ProjectStatus`, `ImportBatchStatus`, `IssueSeverity`, `AgencyStatus`, `ActivitySource`). Includes geography (`District` → `Constituency`/`Block`/`Subdivision`/`Panchayat`), masters (`Scheme`, `FacilityType`, `Agency`, `ConsultantMaster`, type tables), `Project` (`rg_projects`), `ImportBatch`/`ImportIssue`, `ReportRun`, `InteractivePreset`/`PresentationPreset`, `ActivityEvent`, `ReportColumnLayout`, `SoftwareSetting`.
- `schema_models.py`: per-project lifecycle tables, all FK to `Project` via abstract `ProjectLinkedModel` (approvals, sanctions, BOQ, DPR, consultants, events, issues, tender, agreement, EOT, projections, milestones, physical/financial progress, bills).
- Import: `parser.py` (`parse_district_wise`, import template) → `services.py` (`create_import_batch`, `remap_import_batch`, `apply_import_batch`; amounts in crore are converted to rupees). Endpoints under `ingest/`.
- Register and stages: `master_grid.py` (register rows), `master_crud.py` (add/edit/delete projects), `lifecycle.py` (stage CRUD at `projects/<id>/lifecycle/<kind>/`), `project_export.py` (round-trip "full data" workbook), `register_export.py`.
- Reports: `abstract.py`, `generators.py`, `interactive.py`, `scheme_dashboard.py`, `presentations.py` (+ `pptx_design.py`, `pptx_table_layout.py`), `projections.py`.
- Presets and layouts: `preset_sharing.py` (My Reports / Global, copy-to-mine), `column_layouts.py`.
- Audit: `project_audit.py` + `middleware.py` (`CurrentUserMiddleware` sets the acting user), `project_audit_service.py`, `audit.py` (row snapshots with SU restore), `activity.py` (field-level activity log).
- Other: `official_geo.py` (official names and aliases), `cleanup.py` (merge identity values), `consultant_allocation.py` + `allocation_api.py`, `software_settings.py` (key/value settings such as upload limits), `stored_files.py` (signed-token file streaming, paths never sent to the browser), `seeds.py`, `subset_copy.py` (used only by migration 0032).
- `views.py` (~5k lines) holds most endpoints.

**View conventions.** Plain Django function views returning `JsonResponse` (`FileResponse`/`HttpResponse` for files), with `@csrf_exempt` and `@require_GET`/`@require_POST`. No DRF viewsets or serializers, although DRF and SimpleJWT are configured. Shared helpers come from `core_app/view_helpers.py`: `parse_request_body`, `parse_bool`/`parse_decimal`/`parse_int`/`parse_date_value`/`aware_datetime`, `serialize_date` (`DD/MM/YYYY`)/`serialize_datetime`/`serialize_decimal`, `base_timestamps`/`active_model_fields`, `method_not_allowed`.

**Permissions** (`authentication/access.py`), checked inline in views:
- Roles (`User.Role`): `SU` (Super User), `ADMIN`, `EDITOR` ("Engineer"), `READER`. SU/ADMIN are state level.
- Operations: state level gets all; EDITOR gets view/add/edit; READER gets view only. Use `can_view`/`can_add`/`can_edit`/`can_delete`, plus `can_edit_record`/`can_delete_record` for ownership and time windows.
- Modules (`SOFTWARE_MODULES`: dashboard, projects, ingest, interactive, abstract, presentations), checked with `has_module`.
- District scope: `apply_project_scope`, `can_access_district`, and `?scope_district=`. Per-user rows are in `UserAccess`.
- View-level guards such as `_admin_guard` in `report_gen/views.py`.

**Auth** is session-cookie based: `django.contrib.auth.login()` in `authentication/views.py`, and `withCredentials: true` on the frontend. No JWTs are issued. Endpoints under `api/oauth/`: login, logout, forgot/reset/change-password, profile, session, version, `team/`, `access/`.

**Other apps:**
- `egress_services`: email/sms/slack channels, dispatchers, notifications. Use it instead of calling `send_mail`/Slack directly.
- `utility`: `BaseModel`, exception handler, file storage/uploads, encryption, logging, commands `createadmin`, `backup-db-data`, `phone-number-check`.

### Frontend (`frontend/src/app`)
- **Routing** (`app.routes.ts`): `login`, `forgot-password`, `reset-password` are public. Everything else sits under `AdminLayoutComponent` (`authGuard`, `passwordResetGuard`):
  - `ChooserLayoutComponent` hosts home (workspace chooser), `account`, and `manage-team` (`adminGuard`).
  - `InternalAdminLayoutComponent` (`workspaceGuard`) hosts `INTERNAL_ADMIN_ROUTES` → `reports` → `workspaces/reports-workspace/reports.routes.ts`.
- **Reports routes:** hub, scheme-dashboard, `ingest/:tab`, `register` and `register/:projectId/stages`, interactive, abstract, presentations, `configuration/columns|access`, and `configuration/software/*` (`suGuard`). Module routes use `reportsModuleGuard` with `data.module`, matching the backend `SOFTWARE_MODULES`.
- `workspaces/reports-workspace/`: `reports-pages/` (screens), `reports-services/reports-api.service.ts` (base `${API_ORIGIN}/api/app/report-gen`), `reports-config/navigation.config.ts` (`REPORTS_NAV_ITEMS`; add a nav entry when adding a page).
- `workspaces/gpms-workspace/` is only auth and team now: login/forgot/reset pages, manage-team, sidebar, `AuthService`, guards, `layout.service.ts`.
- `shared/`: `api-origin.ts`, `district-scope.interceptor.ts` (the only interceptor), project audit component, and `components/` (btn, data-table, page-header, photo-capture, protected-file, spinner, status-badge, upload-hint).
- `AuthService` keeps the user in `localStorage['user']`. `authGuard` checks that copy, not the server session.

## Conventions
- User-facing dates are `DD/MM/YYYY`, datetimes `DD/MM/YYYY HH:mm` (`.cursor/rules/date-format.mdc`).
- Forms grow to fit their fields; no viewport-capped inner scrollers (`.cursor/rules/form-layout.mdc`).

## Known gotchas
- **Local dev port is 8000, not 3001.** `manage.py` pins `runserver.default_port = "8000"`, and `shared/api-origin.ts` uses `http://localhost:8000` when the page is on port 4200. Port 3001 is production only (gunicorn in `django-entrypoint.sh`, `EXPOSE 3001`). The README's `localhost:3001` is wrong for local use.
- **DEV login skips the password.** When `DEBUG` is on and `environment=DEV`, `_is_local_login()` logs in any existing username/email without a password check.
- **No Celery app is defined.** `BMSICL/__init__.py` is empty and there is no `BMSICL/celery.py`, yet `django-entrypoint.sh` and `celery-start.sh` run `celery --app=BMSICL ...`. The two `@shared_task`s (`send_slack`, `send_emails_to_devs`) therefore have no worker.
- `report-gen/` at the repo root is data and tooling, not the `report_gen` Django app.
- `subset_copy.py` is tied to migration 0032; its source columns were dropped in 0064.
- Same production server as `bmsicl-ets` (`ets-ba` :3002, `ets-fd` :8081). See `deployment/deploy.md`.
