# BMSICL Report Generation — Data Model

Derived from `DATA_INVENTORY.md`. Models the single entity the 24 workbooks all describe:
a construction project at a facility, tracked through procurement and progress.

Design rules, all of them a direct response to a measured problem in the inventory:

- **Dimensions are tables, not strings.** Kills the 56-spellings-for-38-districts problem (Q1).
- **Progress is an append-only time series.** Kills the `Progress as on <date>`-as-column-name
  problem (Q2, Q10) and makes deltas computed rather than typed.
- **Every money value carries its unit.** Kills the Cr/Lakh ambiguity (Q4).
- **Every parsed value keeps its original string.** Nothing is silently lost when
  `"349.78 (A/A Received- 629.18)"` becomes a number (Q3, Q5).
- **Status is a small enum plus separate stage/blocker fields.** Kills the 23-values-in-one-column
  problem (Q6, Q7).
- **The system mints its own project ID.** `Sl. No.` is a row number, not a key (Q8).

---

## 1. Entity overview

```
                  ┌───────────────┐
                  │   district    │──┐
                  └───────────────┘  │
                  ┌───────────────┐  │   ┌──────────────────────┐
                  │ constituency  │──┼──▶│                      │
                  └───────────────┘  │   │                      │
                  ┌───────────────┐  │   │       project        │
                  │     block     │──┘   │  (the core entity)   │
                  └───────────────┘      │                      │
                  ┌───────────────┐      │                      │
                  │    scheme     │─────▶│                      │
                  └───────────────┘      └──────────┬───────────┘
                  ┌───────────────┐                 │
                  │ facility_type │────────────────▶│
                  └───────────────┘                 │
                  ┌───────────────┐                 │
                  │    agency     │────────────────▶│
                  └───────────────┘                 │
                                                    │
        ┌────────────────┬──────────────────┬────────┴─────────┬──────────────────┐
        ▼                ▼                  ▼                  ▼                  ▼
┌───────────────┐ ┌──────────────┐ ┌─────────────────┐ ┌──────────────┐ ┌──────────────┐
│  tender_event │ │   contract   │ │progress_snapshot│ │fund_forecast │ │ project_note │
│  (lifecycle)  │ │  (1 active)  │ │  (append-only)  │ │ (by month)   │ │ (status/rmk) │
└───────────────┘ └──────────────┘ └─────────────────┘ └──────────────┘ └──────────────┘
                          │
                          ▼
                  ┌──────────────┐
                  │  time_extn   │
                  │ (EOT grants) │
                  └──────────────┘
```

---

## 2. Dimensions

### `district`
| Field | Type | Notes |
|---|---|---|
| `district_id` | PK | |
| `name_en` | text | Canonical English, e.g. `Purnea` |
| `name_hi` | text | Devanagari, for Hindi reports |
| `division` | text | Bihar administrative division |

### `district_alias`
The fix for Q1. Every raw spelling ever seen maps here; import fails loudly on an unseen spelling
rather than silently creating a 39th district.

| Field | Type | Notes |
|---|---|---|
| `alias` | PK, text | Lowercased, trimmed raw value: `purnia`, `gaya ji`, `kamiur`, `ar` |
| `district_id` | FK | Nullable — `ar` maps to nothing and must be resolved by a human |

Seed set required at minimum: `purnia`→Purnea · `gaya ji`,`gaya ji`→Gaya ·
`kaimur (bhabua)`,`kamiur`→Kaimur · `east chamaparan`→East Champaran · `jahanabad`,`jehanabad.`→Jehanabad ·
`muzzafarpur`→Muzaffarpur · `muzafffarpur`→Muzaffarpur (the sheet-name typo) · `saharsha`→Saharsa ·
`bhojpur.`→Bhojpur, plus case-folding for all 38.

### `constituency` (Vidhan Sabha)
| Field | Type | Notes |
|---|---|---|
| `constituency_id` | PK | |
| `name_en`, `name_hi` | text | |
| `district_id` | FK | |

Needed because the Vidhan Sabha abstract is a standing report and MLAs ask constituency-wise
questions. Source data has 233+ distinct values with the same spelling-variance problem.

### `block`
| Field | Type | Notes |
|---|---|---|
| `block_id` | PK | |
| `name_en`, `name_hi` | text | |
| `district_id` | FK | |

### `location`
The finest grain. The master sheet flattens this to one text column, but the Conventional HWC file
proves `Panchayat` and facility name are tracked separately — see open question 5 in the inventory.

| Field | Type | Notes |
|---|---|---|
| `location_id` | PK | |
| `block_id` | FK | |
| `panchayat` | text, null | Only present in the Conventional HWC source |
| `village` | text, null | |
| `facility_name` | text | e.g. `S.K.M.C.H Muzaffarpur`, `Sadar Hospital`, `HWC Bejhadih` |
| `ward_no` | int, null | Urban only (`UHWC` sheet) |
| `ulb_name` | text, null | Urban local body — Nagar Nigam / Parishad / Panchayat |
| `is_urban` | bool | |

### `scheme`
Funding programme. Collapses the 13 raw `Source of Fund` values to ~9.

| Field | Type | Notes |
|---|---|---|
| `scheme_id` | PK | |
| `code` | text | `PM-ABHIM`, `XV-FC`, `SHS`, `NHM`, `PMJVK`, `ECRP-II`, `7-NISHCHAY`, `HEALTH-DEPT`, `AGRI-DEPT`, `AYUSH`, `CSS`, `STATE` |
| `name_en`, `name_hi` | text | Hindi needed for the 7-Nishchay report |
| `funder` | enum | `CENTRE` / `STATE` / `CENTRALLY_SPONSORED` |
| `reporting_format` | text, null | Which funder template this scheme must be reported in |

Alias map required: `Health Deptt.` / `Health Dept.` / `Health Dept` → one row; `15th-FC` → `XV-FC`.

### `facility_type`
| Field | Type | Notes |
|---|---|---|
| `facility_type_id` | PK | |
| `code` | text | `HWC`, `APHC`, `CHC`, `UPHC`, `UHWC`, `BPHU`, `CCB`, `GMCH`, `MCH`, `SDH`, `MODEL_HOSPITAL`, `DRUG_WAREHOUSE`, `DRUG_CONTROL_OFFICE`, `HSC`, `TRAUMA_CENTRE`, `MNCU`, `DEIC`, `BLOOD_BANK`, `SKILL_CENTRE`, `STAFF_QUARTER`, `NURSING_COLLEGE`, `AYUSH_COLLEGE`, `AGRI_OFFICE`, `BOUNDARY_WALL`, `MISC` |
| `name_en`, `name_hi` | text | |
| `construction_mode` | enum, null | `CONVENTIONAL` / `PREFAB` — a real distinction for HWC |
| `bed_count` | int, null | `50 Bedded CCB` vs `100 Bedded CCB` |
| `standard_unit_cost` | money, null | Abstract reports multiply count × unit cost |
| `sheet_aliases` | text[] | Master-sheet names that map here, so import is data-driven |
| `major_project_class` | text, null | Closed list used to generate `Major projects (1).xlsx` from the district-wise register: `GMCH_GOI`, `GMCH_GOB`, `MODEL_HOSPITAL`, `MCH`, `SDH`, `OTHER_MAJOR`, `AYUSH_COLLEGE`, `SADAR_HOSPITAL`. Null = not in that pack. Name-string matching is not enough (`Sadar Hospital` / `District Hospital` appear on more than one sheet). |

### `agency` (contractor)
368 raw strings collapse to far fewer real firms.

| Field | Type | Notes |
|---|---|---|
| `agency_id` | PK | |
| `name` | text | Canonical |
| `city` | text, null | Often embedded: `Reliable Enterprises, Mithapur, Patna` |
| `is_jv` | bool | `INSCPL & BRCC (JV)`, `KCL-CCEL (JV) Gujrat` |
| `is_blacklisted` | bool | Remarks say `Contractor has been Blacklisted`, `debbared vide letter no…` |
| `blacklist_ref` | text, null | |

### `agency_alias`
Essential — the data contains `Trans Energy & Construction Co.` **and**
`Trans Energy & Construction Company` (44 + 34 rows), `M/S Narayani Technos Pvt. Ltd.` **and**
`M/s Narayni Technos Pvt. Ltd, SIwan`, plus `Ganpati Infra. Old name: V S Associates` which records
a rename inline. Contractor-performance reporting is impossible without this table.

---

## 3. Core entity

### `project`
One row per construction work. Slow-changing attributes only — anything time-varying lives in a
child table.

| Field | Type | Notes |
|---|---|---|
| `project_id` | PK | **System-minted, stable.** Not `Sl. No.` |
| `natural_key` | text, unique | `district|block|location|facility_type` slug, for idempotent re-import |
| `natural_key_collision_seq` | int | Disambiguates the 135 known duplicate keys (Q8) |
| `facility_type_id` | FK | |
| `scheme_id` | FK | |
| `district_id`, `constituency_id`, `block_id`, `location_id` | FK | Denormalised for query speed; `constituency_id` nullable (7-Nishchay sheet has no Vidhan Sabha column) |
| `project_name` | text | Raw `Name of Project`, kept verbatim |
| `description` | text, null | Long form from `Project Details` in older files |
| `aa_amount` | money | Administrative Approval, **normalised to a single base unit** |
| `aa_amount_raw` | text | Original string, e.g. `349.78 (A/A Received- 629.18)` |
| `aa_amount_revised` | money, null | The `(A/A Received- …)` / `Revised TS` figure |
| `aa_date` | date, null | Sometimes fused into the amount cell |
| `dpr_amount` | money, null | Only present in funder formats |
| `status` | enum | See §4 |
| `stage` | enum, null | See §4 |
| `blocker` | enum, null | See §4 |
| `expected_completion_date` | date, null | Current best estimate |
| `expected_completion_raw` | text | Original string |
| `is_dropped`, `is_to_be_dropped` | bool | Two distinct states in the source vocabulary |
| `is_inaugurated`, `is_stone_laid` | bool | From the Vidhan Sabha detail sheets |
| `parent_project_id` | FK, null | For `Combined with Model Hospital` rows (Q9) |
| `count_in_rollups` | bool | `false` for combined children — prevents double counting |
| `source_file`, `source_sheet`, `source_row` | text/int | Provenance for every row |
| `created_at`, `updated_at` | timestamp | |

`money` is a composite everywhere it appears: `(amount_base numeric, unit enum('CR','LAKH','RUPEE'),
raw text)`. Store `amount_base` in rupees; render in Cr or Lakh per report.

### `contract`
Separated from `project` because retendering produces a second contract for the same project, and
the source data shows exactly that (`Previous tender cancelled`, `Retender`).

| Field | Type | Notes |
|---|---|---|
| `contract_id` | PK | |
| `project_id` | FK | |
| `agency_id` | FK, null | |
| `agreement_amount` | money | |
| `agreement_amount_raw` | text | e.g. `5538.12 17.02.2021`, `Work allotted in package` |
| `is_package` | bool | `(Package)` — amount covers several projects, must not be summed naively |
| `package_ref` | text, null | |
| `agreement_date`, `work_order_date`, `start_date` | date, null | |
| `duration_months` | int, null | `4 months` also appears as text |
| `scheduled_completion_date` | date, null | `start_date + duration`, or as given |
| `is_active` | bool | False for cancelled/retendered |
| `cancelled_reason` | text, null | |
| `*_raw` | text | Original string for each parsed date |

### `time_extension` (EOT)
Remarks are full of `EOT granted upto 30-09-2024`, `EOT recommended upto 31.05.2025`,
`EOT granted upto 30-04-2025 with panelty`. Delay analysis is a headline ask, so this is structured.

| Field | Type | Notes |
|---|---|---|
| `eot_id` | PK | |
| `contract_id` | FK | |
| `status` | enum | `GRANTED` / `RECOMMENDED` / `PROPOSED` / `REJECTED` |
| `extended_to` | date | |
| `with_penalty` | bool | |
| `granted_on` | date, null | |
| `source_text` | text | The remark it was extracted from |

### `tender_event`
The merged 4-column `Tender` group, unpivoted. Also captures NIT numbers (`NIT-26/ 2025`).

| Field | Type | Notes |
|---|---|---|
| `tender_event_id` | PK | |
| `project_id` | FK | |
| `event_type` | enum | `NIT_PUBLISHED` / `TEC_COMPLETED` / `FINANCIAL_OPENED` / `LOA_ISSUED` / `CANCELLED` / `RETENDER` |
| `event_date` | date, null | Source often has only `Yes`, no date |
| `occurred` | bool | Handles `Yes`/`yes`/blank |
| `nit_ref` | text, null | |
| `attempt_no` | int | 1 for first tender, 2+ for retenders |

---

## 4. Controlled vocabularies

The fix for Q6/Q7. The source conflates three orthogonal things in one free-text column; they are
split here.

### `status` — where the project is in its lifecycle (mutually exclusive)
| Value | Maps from source terms |
|---|---|
| `NOT_STARTED` | `Work not started`, `Work to be started` |
| `IN_TENDER` | `In Tender`, `Tender`, `Tender/Retender`, `Tender Floated` |
| `TENDER_FINALISED` | `Tender finalised`, `TEC Completed` |
| `LOA_ISSUED` | `LoA Issued`, `LOA/Ag.`, `Agreement done` |
| `IN_PROGRESS` | `Progress`, `Work in progress`, `WIP`, and every `<stage> N%` string |
| `COMPLETED` | `Completed`, `completed`, `yes`, `Complete` |
| `HANDED_OVER` | `Completed & Handover`, `handed over` |
| `TO_BE_DROPPED` | `To be Dropped`, `TBD` |
| `DROPPED` | `Dropped` |
| `ON_HOLD` | `work stopped by contractor`, `Cancelled` |

### `stage` — construction milestone, only meaningful when `status = IN_PROGRESS`
Ordered, and this ordering is what makes a progress-stage report possible:

`LAYOUT` → `FOUNDATION` → `PLINTH` → `TIE_BEAM` → `COLUMN` → `ROOF_SLAB` → `BRICKWORK` →
`PLASTER` → `PUTTY` → `TILING` → `PLUMBING_ELECTRICAL` → `FINISHING` → `EXTERNAL_SERVICES`

Extracted from strings like `Roof Slab Casted 40%`, `plaster work upto complete 55%`,
`1st floor roof shuttering (45%)`, `Plumbing & Electrical Fitting 90%`. Keep `stage_raw` always.

### `blocker` — why it is not moving, independent of status
`LAND_NOT_AVAILABLE` (`Land Issue`, `land not available`, `Land Issue/ NoC awaited`) ·
`NOC_AWAITED` · `FUND_AWAITED` · `DRAWING_REVISION` (`Revised drawing was issued on…`) ·
`CONTRACTOR_STOPPED` · `CONTRACTOR_BLACKLISTED` · `APPROVAL_PENDING` ·
`UTILITY_SHIFTING` (`Overhead wire shifting work in progress`) · `LEGAL` · `OTHER`

Blockers are what senior officials actually act on, and today they are buried in `Remarks`.

---

## 5. Time series — the crux of the design

### `progress_snapshot`
**Append-only. One row per project per review date.** This single table replaces
`Progress as on 15-05-2026`, `Progress as on 20/04/26`, and `Difference since last review`.
Deltas are never stored; they are computed with `LAG()` over `as_on_date`.

| Field | Type | Notes |
|---|---|---|
| `snapshot_id` | PK | |
| `project_id` | FK | |
| `as_on_date` | date | Part of the natural key |
| `physical_pct` | numeric(5,2) | **Normalised to 0–100 on import** (Q2) |
| `financial_pct` | numeric(5,2) | Same |
| `pct_scale_inferred` | enum | `AS_GIVEN` / `RESCALED_FROM_FRACTION` / `AMBIGUOUS` — audit trail for the Q2 fix |
| `expenditure_to_date` | money, null | `Financial expenditure incurred (in Cr.)` |
| `expenditure_raw` | text | `130.16CR`, `nil`, `mentioned in Model Hospital sheet.` |
| `fund_required_now` | money, null | `Upto Date fund required in this month` |
| `current_status_text` | text | The `Current Status` narrative, verbatim |
| `remarks_text` | text | `Remarks`, verbatim |
| `stage`, `blocker`, `status` | enum, null | As assessed at this date |
| `bill_submitted_amount` | money, null | Tail columns, currently unused but headers exist |
| `bill_submitted_date` | date, null | |
| `source_file`, `source_sheet`, `source_row` | | Provenance |
| `imported_at` | timestamp | |

Unique on `(project_id, as_on_date)`.

Everything valuable follows from this one table:

```sql
-- "Difference since last review", computed rather than hand-typed
SELECT project_id, as_on_date, physical_pct,
       physical_pct - LAG(physical_pct) OVER w AS physical_delta,
       financial_pct - LAG(financial_pct) OVER w AS financial_delta
FROM progress_snapshot
WINDOW w AS (PARTITION BY project_id ORDER BY as_on_date);
```

Zero-movement detection, S-curves, velocity, months-to-completion forecasts, and every
month-on-month comparison in the current workbook set are all queries against this.

### `fund_forecast`
The 7 rolling `Fund requirement for <Month>'26` columns, unpivoted. Storing them as columns is why
the header has to be rewritten every month.

| Field | Type | Notes |
|---|---|---|
| `forecast_id` | PK | |
| `project_id` | FK | |
| `forecast_as_on` | date | Which review produced this forecast |
| `target_month` | date | First of the month being forecast |
| `amount` | money | |
| `amount_raw` | text | `Nil`, `60 Cr` |

Unique on `(project_id, forecast_as_on, target_month)`. Keeping `forecast_as_on` means forecast
accuracy becomes measurable — did we actually spend what we said we would?

### `project_note`
Free-text audit trail, so narrative history is not overwritten each month.

| Field | Type | Notes |
|---|---|---|
| `note_id` | PK | `project_id` FK, `as_on_date`, `note_type` (`STATUS`/`REMARK`/`LAND`/`EOT`/`OTHER`), `body`, `extracted_facts` (jsonb) |

---

## 6. Import support

### `import_batch`
| Field | Notes |
|---|---|
| `batch_id` PK · `source_filename` · `file_sha256` · `as_on_date` · `imported_by` · `imported_at` · `row_count` · `warning_count` · `status` (`PENDING`/`APPLIED`/`REJECTED`) |

Hashing the file catches the duplicate-file problem (§3.3 of the inventory) automatically.

### `import_issue`
The human review queue. Given Q1–Q9, this is a first-class feature, not error handling.

| Field | Notes |
|---|---|
| `issue_id` PK · `batch_id` FK · `source_sheet` · `source_row` · `column_name` · `raw_value` · `issue_type` · `severity` (`BLOCKER`/`WARN`/`INFO`) · `suggested_value` · `resolved_by` · `resolved_value` |

`issue_type` covers exactly the measured problems: `UNKNOWN_DISTRICT_ALIAS`,
`AMBIGUOUS_PCT_SCALE`, `UNPARSEABLE_NUMBER`, `AMBIGUOUS_DATE_FORMAT`, `UNKNOWN_UNIT`,
`DUPLICATE_NATURAL_KEY`, `UNMAPPED_STATUS_TERM`, `PACKAGE_AMOUNT`, `COMBINED_PROJECT`.

Resolutions should be persisted as alias rows so the same value never needs deciding twice.

### `report_definition` / `report_run`
Reports are configuration, not code — each of the ~10 in `REPORT_CATALOGUE.md` is a
(filter, projection, grouping, template, locale) tuple. `report_run` records what was generated,
from which snapshot date, by whom, so any circulated PDF can be reproduced exactly.

---

## 7. Derived views to materialise

| View | Definition | Feeds |
|---|---|---|
| `v_project_current` | `project` ⨝ latest `progress_snapshot` | Almost every detail report |
| `v_project_delta` | Current vs previous snapshot, with `LAG()` deltas | Monthly review pack |
| `v_status_rollup` | Count + A/A sum by (scheme, facility_type, status) | All abstract reports |
| `v_district_rollup` | Same, grouped by district | District-wise report |
| `v_constituency_rollup` | Same, grouped by constituency | Vidhan Sabha abstract |
| `v_delayed_projects` | `scheduled_completion_date < today AND status != COMPLETED`, with latest EOT | Delay/EOT report |
| `v_stalled_projects` | `physical_delta = 0` across N consecutive snapshots | Exception report |
| `v_agency_performance` | Per agency: project count, avg delay, avg physical %, blacklist flag | Contractor review |
| `v_cash_flow` | `fund_forecast` pivoted by target month | Fund requirement projection |

---

## 8. Mapping the source columns to this model

Every column of the canonical review row, and where it lands:

| Source column | Target |
|---|---|
| `Sl. No.` | *discarded* — provenance only |
| `District Name` | `district` via `district_alias` |
| `Vidhan Sabha` | `constituency` |
| `Block` | `block` |
| `Location` | `location.facility_name` |
| `Name of Project` | `facility_type` + `project.project_name` |
| `Source of Fund` | `scheme` |
| `A. A Amount (In Cr./Lakh)` | `project.aa_amount` (+ `_raw`, `_revised`), unit from header |
| `Tender / NIT Publish Date` | `tender_event(NIT_PUBLISHED)` |
| `Tender / TEC Completed` | `tender_event(TEC_COMPLETED)` |
| `Tender / Financial Complete` | `tender_event(FINANCIAL_OPENED)` |
| `Tender / LoA Issued` | `tender_event(LOA_ISSUED)` |
| `Name of Agency` | `agency` via `agency_alias` → `contract.agency_id` |
| `Agreement Amount (Cr.)` | `contract.agreement_amount` (+ `is_package`) |
| `Agreement Done & Work order Issued Date` | `contract.agreement_date`, `.work_order_date` |
| `Date of Start` | `contract.start_date` |
| `Duration In Month` | `contract.duration_months` |
| `Date of Completion` | `contract.scheduled_completion_date` |
| `Progress as on <date> / Physical (%)` | `progress_snapshot.physical_pct` @ `as_on_date` |
| `Progress as on <date> / Financial (%)` | `progress_snapshot.financial_pct` @ `as_on_date` |
| `Financial expenditure incurred (in Cr.)` | `progress_snapshot.expenditure_to_date` |
| `Upto Date fund required in this month` | `progress_snapshot.fund_required_now` |
| `Difference since last review / *` | *discarded* — recomputed via `LAG()` |
| `Fund requirement for <Month>'26` | `fund_forecast` row per month |
| `Current Status` | `progress_snapshot.current_status_text` → `stage`, `blocker` |
| `Remarks` | `progress_snapshot.remarks_text` → `time_extension`, `blocker`, `agency.is_blacklisted` |
| `Expected date of Completion` | `project.expected_completion_date` |
| `Land Issue Details` | `project_note(LAND)`, `blocker` |
| `Bill Amount Submitted in (HQ)` / `Date of Bill Submitted` | `progress_snapshot.bill_submitted_*` |
| `Ward No.`, `Name of ULB` (UHWC only) | `location.ward_no`, `.ulb_name` |
| `Panchayat`, `Name of HSC` (Conventional HWC only) | `location.panchayat`, `.facility_name` |
| `DPR Amount` (funder formats only) | `project.dpr_amount` |
| `Inaugurated/ Stone Laying` (VS detail only) | `project.is_inaugurated`, `.is_stone_laid` |
