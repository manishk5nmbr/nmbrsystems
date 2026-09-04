# BMSICL Report Generation — Application Plan

How to build the system described in `DATA_INVENTORY.md`, `DATA_MODEL.md`, and
`REPORT_CATALOGUE.md`.

**Stack (locked):** Django · Angular · PostgreSQL.

> **Where this lives:** application code, source Excel, and this analysis are in
> `bmsicl-software`. Django app `report_gen` is at `api/app/report-gen/`; the UI is
> `localhost:4200/reports/`; workbooks and notes are in `report-gen/`. Official
> extracts are **R1–R5** (Major projects, PM-ABHIM, XV-FC, 7-Nishchay, NHM), all
> derived from the district-wise master. Older catalogue numbering in
> `REPORT_CATALOGUE.md` is superseded for those five files.

The job is not “a dashboard with some Excel export”. It is: ingest messy workbooks into one
normalised store, keep a review-dated progress time series, and emit the exact XLSX/PDF layouts
officials already sign. The operational register is the `District wise report`. If a generated
`Major projects` pack does not match the existing one, the app will not be used.

---

## 1. What we are building

One web application used by BMSICL HQ (and later field units) that:

1. **Ingests** the District-wise report (operational register) and later the Master Sheet
   (review-pack columns) and Conventional HWC file into Postgres.
2. **Holds** one `project` row per construction work, plus an append-only `progress_snapshot`
   per review date.
3. **Lets a human resolve** import issues (unknown district, ambiguous %, unparseable amount)
   instead of silently guessing.
4. **Generates** reports R1–R15 from a chosen `as_on_date` — never from “now”. R15 (Major
   projects) is always a filter of the same store as R1.
5. **Replaces** the 22 files in `docs/reports/` so those are no longer typed by hand.

Excel remains the interface at both ends: upload in, download out. Angular is the control
surface around that (import queue, project search, report parameters, status review).

---

## 2. Architecture

```
┌─────────────┐     REST/JSON      ┌──────────────────────┐     SQL      ┌────────────┐
│   Angular   │ ◄────────────────► │  Django (API)        │ ◄──────────► │ PostgreSQL │
│  (SPA UI)   │                    │                      │              └────────────┘
└─────────────┘                    │  apps:               │                    ▲
       │                           │   geo, catalog,      │                    │
       │ upload / download         │   projects, progress,│              window fns
       ▼                           │   ingest, reports,   │              LAG() deltas
┌─────────────┐                    │   accounts           │
│  .xlsx in   │ ──openpyxl parse──►│                      │
│  .xlsx/.pdf │ ◄─openpyxl/weasy── │  in-request, sync    │
└─────────────┘                    └──────────────────────┘
```

**Django owns the domain.** Models match `DATA_MODEL.md` 1:1. Import, validation, snapshot
writes, and report rendering all live here. Angular never talks to Postgres.

**Angular owns the workflow.** Import upload + issue queue, project list/detail, snapshot
entry for the monthly review, report parameter form + download history. It does not reimplement
business rules.

**Postgres owns history and rollups.** `progress_snapshot` is append-only with a unique
`(project_id, as_on_date)`. Deltas, stalled detection, and S-curves are SQL (`LAG()` over
that table), not Python loops and not extra stored columns.

**Import and reports run in the request.** ~6,700 district-wise rows and a 39-sheet district
workbook are small enough for openpyxl in-process. No Celery, no Redis. Raise Django/nginx timeouts
for those two endpoints if a run ever goes past ~30s; do not add a job queue until that happens.

---

## 3. Repository layout

Monorepo. Two packages, one database.

```
backend/                 Django project
  config/                 settings, urls, wsgi
  apps/
    accounts/             users, roles (HQ / district / read-only)
    geo/                  district, alias, constituency, block, location
    catalog/              scheme, facility_type, agency, agency_alias
    projects/             project, contract, tender_event, time_extension
    progress/             progress_snapshot, fund_forecast, project_note
    ingest/               import_batch, import_issue, parsers, column maps
    reports/              report_definition, report_run, xlsx/pdf templates
  templates/reports/      openpyxl starter workbooks (letterhead, merged headers)
frontend/                 Angular workspace
  src/app/
    ingest/
    projects/
    reports/
    shared/
```

Source Excel in `docs/` stays as **fixtures for golden tests**, not as runtime data.
`docs/reports/` files become the expected output of those tests (R1 round-trip, R15 first).

---

## 4. Stack choices (and why)

| Piece | Choice | Why |
|---|---|---|
| API | Django 5 + Django REST Framework | Angular expects a REST/JSON API; DRF serializers map cleanly onto the model. Django admin is useful on day one for alias tables. |
| DB | PostgreSQL 16 | Window functions for `LAG()`, `JSONB` for `extracted_facts`, `numeric` for money in rupees, partial unique indexes. |
| Excel | openpyxl | Already proven on these files. Header-text mapping, two-row merged headers, template fill. Import and report generation run **in the request** — this dataset does not need a job queue. |
| PDF | WeasyPrint from HTML | Letterhead + Hindi is easier as HTML/CSS than ReportLab. XLSX is still the primary official artifact. |
| Auth | Django auth + JWT (`djangorestframework-simplejwt`) | HQ users first; later district-scoped tokens. |
| i18n | Angular `@ngx-translate` + Unicode Devanagari in DB (`name_hi`) | R7 needs Hindi. Kruti Dev is an export-time transliteration, not a storage format. |
| UI kit | Angular Material | Dense tables, filters, file upload, dialogs — enough. Do not build an Excel clone in the browser. |

Out of scope for v1: GIS maps, mobile apps, real-time collaboration, replacing e-office.

---

## 5. Data layer (Postgres)

Implement `DATA_MODEL.md` as Django models. Non-negotiable constraints:

- **Money** is always stored in rupees (`numeric(18,2)`) plus `unit_as_entered` (`CR` / `LAKH` /
  `RUPEE`) and `amount_raw` (original string). Reports pick Cr vs Lakh at render time.
- **Percentages** stored 0–100. `pct_scale_inferred` records whether import rescaled a 0–1 value.
- **`progress_snapshot`** unique on `(project_id, as_on_date)`. No updates in place for a
  published review date — a correction is a new import batch against the same date, or an
  explicit amend with audit.
- **`district_alias.alias`** unique. Unseen spelling → `import_issue`, never a 39th district.
- **`project.natural_key`** unique together with `natural_key_collision_seq` (the 135 HWC
  collisions). System UUID is the real PK.
- **Postgres views** matching the catalogue: `v_project_current`, `v_project_delta`,
  `v_status_rollup`, `v_district_rollup`, `v_stalled_projects`, `v_delayed_projects`.
  Django reads the views; it does not recompute rollups in Python.

Seed data (fixtures, not typed in the UI):

1. 38 Bihar districts + alias map from `DATA_INVENTORY.md` Q1.
2. Facility types + sheet-name aliases + `major_project_class` (so Master Sheet tabs map
   without code changes, and R15 can filter the district-wise register).
3. Scheme codes (`PM-ABHIM`, `XV-FC`, `SHS`, …) + funder-format aliases.
4. Status / stage / blocker enums with the source-term maps from `DATA_MODEL.md` §4.

Until BMSICL answers the seven open questions in the inventory, the importer **flags and waits**.
It does not invent policy.

---

## 6. Ingestion (the hard part — build first)

A pipeline, not a `pandas.read_excel` into the DB.

```
.xlsx  →  sheet profiler  →  column map (by header text)
       →  row parse (number / date / unit / %)
       →  dimension resolve (alias tables)
       →  natural-key match (existing project or new)
       →  import_issue rows for anything ambiguous
       →  human resolve in Angular
       →  apply batch  →  project + contract + snapshot + forecast
```

Rules taken from the inventory:

| Rule | Implementation |
|---|---|
| Never map by column index | Registry: `{sheet_or_layout: {canonical_field: [header variants]}}` |
| Two-row merged headers | Profiler from `tools/inspect_workbooks.py` — promote into `ingest/` |
| Skip Master Sheet `HW` | Treat as stale duplicate of `HWC` (Q inventory §3.1) |
| Preserve raw strings | Every parsed field has `_raw` |
| Ambiguous % scale | If `0 < v ≤ 1` **and** the same column has values `> 1` in that sheet, flag `AMBIGUOUS_PCT_SCALE` |
| Package amounts | `is_package = true`; do not sum into scheme totals |
| Combined projects | `parent_project_id` + `count_in_rollups = false` |

**First importer target:** `docs/reports/District wise report-29.07.2026.xlsx` (operational
register). Master Sheet is a second mapper — it adds tender dates, fund forecast, and delta
columns the district-wise file does not have. Conventional HWC (`Panchayat`, `Name of HSC`) is
a third mapper once location grain is confirmed.

**Golden test:** re-import the same district-wise file twice → zero new projects, one new snapshot
batch if `as_on_date` differs, issues identical. That is how we know the natural key works.

---

## 7. Angular surfaces (build in this order)

Do not start with a dashboard of charts. Start with the screens that make the data trustworthy.

### 7.1 Import desk
- Upload workbook, pick `as_on_date`, see sheet list + row counts.
- Issue queue: one row per `import_issue`. Filter by type (`UNKNOWN_DISTRICT_ALIAS`, …).
- Resolve action writes an alias / override so the same raw value never comes back.
- Apply / reject batch. Applied batches are immutable.

### 7.2 Project register
- Search: district, scheme, facility type, agency, status, blocker.
- Detail: identity, contract, tender timeline, snapshot history table, EOT list, notes.
- Edit of slow-changing fields (location, scheme) is HQ-only. Progress is **never** edited
  by overwriting a snapshot — it is a new snapshot for a date.

### 7.3 Monthly review entry (later)
Once import is trusted, HQ can enter the next review **in the app** instead of Excel:
physical %, financial %, expenditure, 7-month fund forecast, status text.
This is how `progress_snapshot` grows without another Master Sheet paste.

### 7.4 Report runner
- Pick report (R1–R15), `as_on_date`, filters.
- POST generates the file in the same request; browser downloads XLSX (always) and PDF where
  the catalogue says so.
- Keep a `report_run` row (who, when, params, file) so any circulated copy can be regenerated.
- Re-run with the same params must be possible — legislature reproducibility.

### 7.5 Exception views (after two snapshots exist)
Stalled (R9), delayed / EOT (R10), blockers (R14). These are filtered tables over the
Postgres views, with “export this as XLSX” using the same report engine.

Roles: `admin`, `hq_editor`, `hq_viewer`, later `district_viewer` (row-level by `district_id`).

---

## 8. Report engine

A report is configuration, not a new Django app per file.

```python
ReportDefinition(
    code="R1",
    template="district_wise.xlsx",   # openpyxl starter with letterhead + merged headers
    view="v_project_current",
    group_by="district",             # one sheet per group
    columns=[...],                   # canonical field → Excel header label
    locale="en",                     # R7 = "hi"
    status_labels="abstract_v1",     # per-report mapping of the canonical enum
)
# R15 is the same view with filter=major_project_class IS NOT NULL
# and group_by=major_project_class (8 class sheets, not 38 district sheets).
```

Renderer:

1. Load definition + params (`as_on_date`, filters).
2. Query the view (always `WHERE as_on_date = :d` or “latest snapshot ≤ :d”).
3. Fill the template (renumber `Sl. No.` per sheet, write title date, Cr/Lakh formatting,
   Indian grouping).
4. Write the file to `MEDIA_ROOT`, attach to `report_run`, return it on the same response.

**Acceptance for R1:** ingest `District wise report-29.07.2026.xlsx` and emit it back — same
38 district sheets, same 17 columns, same project grain. That round-trip is the lock-in.

**Acceptance for R15:** generate from that same ingested register and diff sheet set + row
counts against `docs/reports/Major projects (1).xlsx` (8 sheets, ~109 works). Extra columns
the district-wise file does not carry (Revised TS, EOT, Inaugurated, …) may be blank until
those fields are ingested (inventory Q11).

Hindi (R7): store Unicode; optional Kruti Dev converter only on the XLSX download path.

---

## 9. Phased delivery

Aligned with `REPORT_CATALOGUE.md` suggested build order. Each phase ships something a
BMSICL user can click.

| Phase | Duration (indicative) | Backend | Frontend | Proof it worked |
|---|---|---|---|---|
| **0 — Skeleton** | 1 week | Django project, Postgres, DRF, JWT, empty Angular app, CI | Login shell | `migrate` + health endpoint + Angular talks to API |
| **1 — Model + seeds** | 1–2 weeks | All models, enums, district/scheme/facility fixtures, alias seeds | Django admin for aliases | 38 districts in DB; unseen alias rejected |
| **2 — Importer** | 3–4 weeks | District-wise parser, issue types, apply-batch | Import desk + issue queue | District-wise loads; issues for `"ar"`, mixed %, package amounts |
| **3 — Register** | 2 weeks | Project/contract/snapshot APIs, `v_project_current` | Search + detail | ~6,700 projects visible, filterable |
| **4 — R1 + R15** | 2–3 weeks | Report engine, district-wise + major-projects templates | Report runner | Emit R1 round-trip; downloadable Major projects a reviewer can put next to today’s file |
| **5 — R3** | 2 weeks | Full review-row template, computed deltas from `LAG()` | Same runner | Master Sheet shape generated; `Difference since last review` is not typed |
| **6 — Exceptions** | 2 weeks | `v_stalled_projects`, `v_delayed_projects` | R9 / R10 screens + export | First reports Excel cannot produce — this is the sell |
| **7 — Funder + VS** | 2–3 weeks | R4, R5 parameterised definitions | Extra report cards | 8 duplicate workbooks collapse to one runner |
| **8 — Review in-app** | 2–3 weeks | Snapshot write API, forecast rows | Monthly review form | Next month does not require a Master Sheet paste |
| **9 — Money + agencies** | 2 weeks | R11, R12 | Cash-flow pivot, contractor table | Needs ≥2 snapshots to be meaningful |
| **10 — Hindi + depts** | 2 weeks | R6, R7, R8, `name_hi`, Kruti Dev export | Locale toggle | 7-Nishchay abstract in Devanagari |
| **11 — Trends** | later | R13, R14 | Simple charts (not a BI suite) | Needs ~6 months of snapshots |

Phases 0–4 are the MVP (ingest district-wise, emit R1, emit R15). Do not start Phase 7 until R1
and R15 are trusted.

---

## 10. API sketch (DRF)

Keep it boring. Angular modules map 1:1.

```
POST   /api/auth/token/
GET    /api/geo/districts/
GET    /api/catalog/schemes/
GET    /api/catalog/facility-types/

POST   /api/ingest/batches/              multipart .xlsx + as_on_date
GET    /api/ingest/batches/{id}/
GET    /api/ingest/batches/{id}/issues/
PATCH  /api/ingest/issues/{id}/          resolve
POST   /api/ingest/batches/{id}/apply/

GET    /api/projects/                    filters: district, scheme, status, q
GET    /api/projects/{id}/
GET    /api/projects/{id}/snapshots/
POST   /api/projects/{id}/snapshots/     monthly review (Phase 8)

GET    /api/reports/definitions/
POST   /api/reports/runs/                { code, as_on_date, params } → file + report_run id
GET    /api/reports/runs/{id}/           metadata + re-download of a past run
```

No GraphQL. No “generic query builder” for v1. Report SQL stays in views + definition config.

---

## 11. Testing strategy

This domain will lie to you if you only have unit tests on parsers.

1. **Parser fixtures** — one real row per known mess: `"349.78 (A/A Received- 629.18)"`,
   `"1-13-2020"`, `0.85` vs `85`, `"57 lac"`, `"Work allotted in package"`.
2. **Import golden** — District-wise → ~6,700 project rows across 38 district sheets; then
   Master Sheet facility-type counts must match `analysis/generated/_analysis.txt` (8 GMCH-GoI,
   4103 HWC, 475 BPHU, … minus `HW`).
3. **Idempotency** — second import of the same file, same `as_on_date`, is a no-op on
   projects (snapshots may upsert only if we explicitly allow replace-in-batch).
4. **Report shape** — R1 has 38 district sheets + expected headers; R15 has 8 class sheets and
   ~109 detail rows; R2 has the eight status buckets.
5. **Window views** — two snapshots in a test DB; `physical_delta` equals the Excel
   `Difference since last review` formula (`current − previous`).

CI: Postgres service container, `pytest` for backend, `ng test` smoke only until UI
stabilises. Golden xlsx diffs live in `backend/tests/goldens/`.

---

## 12. Auth, audit, ops

- **Who:** HQ data cell (import + resolve + generate), leadership (view + download),
  later district users (read own district).
- **Audit:** every `import_batch`, `import_issue` resolution, `report_run`, and snapshot
  write stores `user_id` + timestamp. Reports going to the Vidhan Sabha must be
  regenerable from `report_run` params.
- **Files:** uploaded xlsx and generated xlsx/pdf stored outside the git repo
  (`MEDIA_ROOT` or object storage). Hash the upload (`file_sha256`) so duplicate-file
  pairs in inventory §3.3 are detected automatically.
- **Deploy (when we get there):** Docker Compose for dev (Django, Angular via nginx,
  Postgres). Three processes, nothing else. Production is the same topology behind the
  organisation’s existing reverse proxy. No Kubernetes, no Redis, no workers in v1.
- **Backups:** Postgres PITR plus a weekly dump of `report_run` files.

---

## 13. Risks and how the plan absorbs them

| Risk | Mitigation |
|---|---|
| BMSICL has not answered the 7 inventory questions | Importer flags; HQ resolves in the queue. Do not block Phase 2 on policy. |
| Generated R15 extra columns blank | Expected until Revised TS / EOT / Inaugurated are ingested (Q11). Row set and class sheets must still match. |
| Users keep editing Excel and re-uploading | Phase 8 (in-app review) is how we stop that. Until then, last applied batch wins and is auditable. |
| 368 agency name variants | Same alias pattern as districts. R12 waits until aliases are decent (Phase 9). |
| Hindi / Kruti Dev | Unicode in DB from day one (`name_hi` nullable). Converter is Phase 10 only. |
| Angular scope creep | No charts until Phase 11. Tables, filters, upload, download. |
| “Just put it all in one Master Sheet model as JSON” | Rejected. That recreates the current mess inside Postgres. |

---

## 14. Immediate next steps (this week)

These are engineering tasks, not more analysis.

1. Scaffold `backend/` (Django + DRF + Postgres) and `frontend/` (Angular).
2. Implement `geo` + `catalog` models and load district / scheme / facility-type seeds
   from the inventory.
3. Port `tools/inspect_workbooks.py` header logic into `apps/ingest/` as a library,
   with tests on the real District-wise report (read-only).
4. Agree with BMSICL, in writing, on the seven open questions — even a “flag and skip
   for now” is enough to start Apply Batch.
5. Seed `major_project_class` from the eight sheets of `Major projects (1).xlsx` so R15
   can be generated from the district-wise register.

Do not write report templates until step 3 can round-trip column maps on every District-wise
sheet except empty `Sheet40`.
