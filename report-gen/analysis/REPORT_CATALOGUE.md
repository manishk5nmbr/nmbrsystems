# BMSICL Report Generation — Report Catalogue

Reports the software must produce, derived from `DATA_MODEL.md`. Reports **R1–R8** and **R15**
already exist as hand-maintained workbooks in `docs/reports/`, so their exact layouts are known and
non-negotiable — an official will reject anything that doesn't look like what they already sign.
**R9–R14** are new, and are the reports the current spreadsheet workflow cannot produce at all.

Every report is one row of `report_definition`: a (filter, projection, grouping, template, locale)
tuple over `progress_snapshot` as of a chosen date.

**Lineage:** R1 is the operational project register (district-wise). **R15 is generated from the
same rows as R1** — a class filter, not a second source. Do not generate R15 from the Master Sheet.

---

## Existing reports to replicate

### R1 — District-wise Project Report
**Replaces** `District wise report-29.07.2026.xlsx` (2.1 MB, 39 sheets, ~6,700 project rows)

The operational register: one sheet per district, 17 columns. HQ maintains this as the live
all-district list. The software must ingest it **and** emit it. R15 (Major projects) is generated
from this grain.

- **Grain** one row per project · **Grouping** one sheet per district, 38 sheets
- **Source** `v_project_current`
- **Columns** the exact 17 already in use: `Sl. No.`, `District Name`, `Vidhan Sabha`, `Block`,
  `Location`, `Name of Project`, `Source of Fund`, `A. A Amount(Cr)`, `Name of Agency`,
  `Agreement Amount (Cr.)`, `Date of Start`, `Date of Completion`, `Physical (%) Progress`,
  `Financial (%) Progress`, `Current Status`, `Remarks`, `Expected date of Completion`
- **Parameters** as-on date, district set, scheme filter
- **Output** XLSX (one sheet per district) + per-district PDF for DM circulation
- **Depends on** the district alias fix (Q1) — without it these totals are wrong today
- **Downstream** R15 is `WHERE major_project_class IS NOT NULL` over this same view

### R15 — Major Projects Pack
**Replaces** `Major projects (1).xlsx` (8 sheets, ~109 works)
**Generated from** the district-wise register (R1), not from the Master Sheet.

Filter the operational register to the closed `major_project_class` list, regroup by class, reshape
columns, and write the leading `Total Sanctioned / Completed / Progress` counter.

- **Grain** one row per major project · **Grouping** one sheet per class
- **Source** `v_project_current` filtered by `facility_type.major_project_class`
- **Sheets** `Medical College.(GOI)` · `Medical College.(GOB)` · `Model Hospital` · `MCH` · `SDH`
  · `Other Major Projects` · `Ayurvedic College` · `Sadar Hospital`
- **Columns** (layout varies slightly by sheet; this is the common set): `North/South`, `Sl. No.`,
  `District Name`, `Project Details`, `Amount of A.A (Rs. in Cr)`, `Agency Name`,
  `Agreement Amount and Date`, `Date of Start./Date of Completion.`, `Physical Status with %age.`,
  `Financial Expenses (Rs. in Cr)`, `Status`, `Revised TS Amount`, `EOT (if any)`,
  `Inaugurated/ Stone Laying`, `Action Taken`, `Remarks`
- **Computed** counter block from status enum; `Project Details` from `project_name` + `location`;
  start/completion concatenated
- **Parameters** as-on date
- **Output** XLSX
- **Gap** several columns are not in the district-wise file (Revised TS, Financial Expenses, EOT,
  Inaugurated, Action taken, North/South). Fill from stored fields when present; otherwise blank
  until those fields are ingested (inventory Q11)
- **Depends on** a seeded `major_project_class` map — string-matching `Name of Project` is not
  enough (`Sadar Hospital` / `District Hospital` land on more than one sheet)

### R2 — Scheme Abstract / Summary of Different Schemes
**Replaces** `Abstract (1).xlsx`

The single page leadership actually looks at.

- **Grain** one row per scheme × facility type · **Source** `v_status_rollup`
- **Columns** `S.No`, `Name of Scheme`, `Nos of Project Approved`, `Total Cost (Approx)`,
  `Unit Cost (In Cr)`, then status buckets `Complete`, `Progress`, `Tender/Retender`, `Land issue`,
  `Work not started`, `Dropped`, `LOA/Ag.`, `Other`, `Other's Remark`
- **Computed** `Total Cost = COUNT × standard_unit_cost`, mirroring the existing `=C*D` formula;
  row and column totals via `SUM`
- **Must handle** the combined/repeated projects flagged in Q9 — `count_in_rollups = false` rows are
  excluded and footnoted rather than silently dropped
- **Output** XLSX + PDF, single page

### R3 — Monthly Review Pack (Master Sheet regeneration)
**Replaces** the 21 sheets of `Master Sheet-15-05-2026 (1).xlsx`

The full review row, one sheet per facility type, with the two-row merged header officials expect.

- **Grain** one row per project · **Grouping** one sheet per facility type
- **Source** `v_project_delta` — and this is the point: `Difference since last review` becomes
  a computed `LAG()` column instead of a hand-typed one, and `Progress as on <date>` headers are
  generated from the parameter instead of renamed by hand
- **Columns** the full canonical layout (§2 of `DATA_INVENTORY.md`), including the rolling 7-month
  `Fund requirement for <Month>` block generated from `fund_forecast`
- **Parameters** current as-on date, comparison as-on date, facility types
- **Output** XLSX with merged headers, conditional formatting on the delta columns
- **Note** generating this from `progress_snapshot` is what stops the `HW`/`HWC` class of stale
  duplicate from ever existing again

### R4 — Vidhan Sabha (Constituency) Abstract
**Replaces** the five `Abstract *` sheets in `Vidhan Sabha (WIP_NS) projects.xlsx`

Currently a new sheet is pasted in every month — the five snapshots in that one file are the
strongest argument for `progress_snapshot`. With the time series, "give me August" is a parameter.

- **Grain** one row per facility type (or per constituency, drill-down)
- **Source** `v_constituency_rollup`
- **Columns** `Sl. No.`, `Name`, `Total Approved`, `Total Working Unit`, `Work in progress`,
  `Work not started`, `Completed`, `Tender`, `Land Issue`, `To be Dropped`, `Dropped`
- **Parameters** as-on date, constituency set
- **Also needs** the detail variant (394-row layout) with `Inaugurated/Stone Laying` and
  `EOT Granted`, and the `CONCATENATE`-built label `"{type} {village} Block- {block} Assembly Name- {ac}"`
  as a generated display column

### R5 — Funder Format Extract (SHS / XV-FC / PM-ABHIM / NHM)
**Replaces** `XV-FC*.xlsx`, `PM-ABHIM*.xlsx`, `NHM Project*.xlsx`, `SHS PROJECTS TILL DATE*.xlsx`
— 8 workbooks, ~40 sheets

One report definition with a scheme parameter, because all four use the same 13-column layout.
This is where the duplicate-file confusion (§3.3) comes from and where it disappears.

- **Grain** one row per project · **Grouping** one sheet per facility-type batch
- **Columns** `Sl. No.`, `Name of Project`, `Village`, `Block`, `District`, `Name of Scheme`,
  `A/A Amount`, `DPR Amount`, `Agreement amount`, `Financial Expenditure`, `Project Completed`,
  `If not completed, expected date of completion`, `Remarks`
- **Parameters** scheme, facility types, as-on date
- **Depends on** the status enum (Q6) — `Project Completed` renders as a clean `Yes`/`No`/`Completed`
  instead of today's 14 variants

### R6 — Scheme Progress Abstract with Unit Economics
**Replaces** `ECRP II.xlsx :: Abstract March`, `New Projects .xlsx :: 232 HSC`,
`NHM Project.xlsx :: Summary`. The same counter-block *pattern* sits on each sheet of
`Major projects (1).xlsx`, but that workbook as a whole is **R15**, not this report.

- **Columns** `Name of Project`, `Total`, `Unit Cost (In Cr.)`, `Total Amount (In Cr.)`,
  `Completed`, `Work in progress`, `Retender`, `Land Issue`, `Work not started`, `Dropped`,
  `Total Unit (Completed+Progress)`, `Amount (In Cr.)`, `Remarks`
- **Computed** reproduces the existing formulas exactly: `Total Amount = Total × Unit Cost`,
  `Total Unit = Completed + Progress`, `Amount = Unit Cost × (Completed + Progress)`

### R7 — 7-Nishchay Progress Report (Hindi)
**Replaces** `7-Nischay Yojna Latest.xlsx :: Abstract`

The only report that is definitively submitted in Hindi. Source is Kruti Dev legacy encoding, so
this needs Unicode Devanagari output with an optional Kruti Dev transliteration for continuity.

- **Columns** (Hindi) क्रम संख्या · योजना का नाम · कुल स्वीकृत योजनाओं की संख्या ·
  प्रशासनिक स्वीकृति की राशि (रु0 करोड़ में) · आवंटन की राशि · व्यय की राशि · भूमि उपलब्ध ·
  निविदा आमंत्रित · निविदा निष्पादित · निविदा प्रक्रियाधीन · कुल LOA निर्गत · कार्यादेश निर्गत ·
  निर्माणाधीन योजनाओं की संख्या · पूर्ण · कार्य प्रारंभ नहीं · अभियुक्ति
- **Title** carries the as-on date in Hindi, e.g. `…अद्यतन (30th June, 2026) तक प्रगति प्रतिवेदन`
- **Requires** `name_hi` on `scheme`, `facility_type`, `district`, `block`, `constituency`

### R8 — Department-wise Progress Report
**Replaces** `Agriculture Department.xlsx`, `Ayush.xlsx`, `Drug control office.xlsx`,
`Drug ware House.xlsx`, `PMJVK Yojana (MSDP).xlsx`

Same shape for every non-health department, parameterised by department.

- **Columns** `Sl. No.`, `District Name`, `Project Details`, `Amount of A.A`, `Agency Name`,
  `Agreement Amount and Date`, `Date of Start./Date of Completion.`, `Physical Status with %age.`,
  `Financial Expenses`, `Remarks`
- **Leading block** the `Total Sanctioned / Completed / Progress` counter rows above the table
  (as in `Ayush.xlsx`, where the real header sits on row 7)
- **Note** amounts are per-metre for boundary walls — the unit must come from `facility_type`

---

## New reports the current workflow cannot produce

### R9 — Exception Report: Stalled Projects
Not possible today, because there is no history to compare against. This is the clearest immediate
payoff of `progress_snapshot`.

- **Filter** `physical_delta = 0` across N consecutive review dates (default N=2), excluding
  `COMPLETED` / `DROPPED`
- **Source** `v_stalled_projects`
- **Columns** project identity, months stalled, last movement date, physical %, `blocker`,
  agency, A/A amount, `current_status_text`
- **Grouping** by `blocker`, then district — so the report is organised by what needs deciding
- **Why it matters** at ~5,470 projects, 4,103 of them HWC, nobody can eyeball this. Today a
  project can sit at the same percentage for a year unnoticed.

### R10 — Delay & Time Extension Report
- **Filter** `scheduled_completion_date < as_on_date AND status NOT IN (COMPLETED, HANDED_OVER, DROPPED)`
- **Source** `v_delayed_projects` ⨝ `time_extension`
- **Columns** project, agency, original completion date, latest EOT (`extended_to`, `with_penalty`),
  days overdue, physical %, expected completion, blocker
- **Buckets** overdue 0–3 / 3–6 / 6–12 / 12+ months
- **Flags** overdue with **no** EOT on record — currently invisible, and the highest-risk category
- **Why it matters** the source data has EOT information scattered across free-text remarks
  (`EOT granted upto 30-04-2025 with panelty`); it has never been aggregated

### R11 — Fund Requirement / Cash Flow Projection
- **Source** `v_cash_flow` — `fund_forecast` pivoted by `target_month`
- **Rows** scheme × facility type; **Columns** next 7 months; **Values** required amount
- **Adds what Excel can't** forecast-vs-actual accuracy, by comparing an earlier
  `forecast_as_on` against realised `expenditure_to_date`. Because forecasts are versioned by
  review date, systematic over-asking becomes measurable per scheme and per agency.
- **Output** XLSX + chart, feeds the department's budget release note

### R12 — Agency / Contractor Performance
- **Source** `v_agency_performance`
- **Columns** agency, active projects, completed, total agreement value, avg physical %,
  avg delay (days), stalled count, blacklist flag
- **Requires** `agency_alias` — otherwise `Trans Energy & Construction Co.` and
  `Trans Energy & Construction Company` are two firms, and the top-25 list in
  `generated/_analysis.txt`
  shows several such splits
- **Why it matters** 368 raw agency strings across ~5,470 projects, with blacklisting recorded only
  as prose in `Remarks`. Procurement has no consolidated view of who is failing.

### R13 — Physical Progress S-Curve / Velocity
- **Source** `progress_snapshot` time series
- **Views** planned vs actual physical % over time, per scheme and per district; monthly completion
  throughput; projected completion date from observed velocity vs the claimed
  `expected_completion_date`
- **Why it matters** turns "85% complete" into "85% and gaining 0.4%/month, so 3 years out, not the
  3 months claimed". This is the strongest argument for the whole system.

### R14 — Blocker Analysis (Land / NoC / Fund)
- **Filter** `blocker IS NOT NULL`
- **Grouping** by `blocker`, then district and constituency
- **Columns** count, blocked A/A value, oldest blocked date, per-project detail from `project_note`
- **Why it matters** land unavailability is visible throughout the source data
  (`Land Not Available`, `30-35% land was made available in Aug 2025 (21 months after…)`) but is
  never quantified. This report tells the department exactly how much capital is frozen and where.

---

## Cross-cutting requirements

**Output formats** XLSX is primary — officials forward and annotate these. PDF for circulation and
signature. A web dashboard is useful but will not replace the file.

**Fidelity to existing layouts** merged two-row headers, `Sl. No.` renumbered per sheet, title row
carrying the as-on date, BMSICL letterhead, and the leading `Total Sanctioned / Completed /
Progress` counter blocks where they exist today. Template-driven `openpyxl` writing is the
pragmatic route.

**Localisation** English and Hindi (Unicode Devanagari, with Kruti Dev transliteration available
for R7 continuity). Indian number formatting throughout: lakh/crore grouping, `₹` where used, and
per-report choice of Cr vs Lakh rendering from the stored base unit.

**Reproducibility** every generated report records its `report_run` — definition, as-on date,
parameters, user, timestamp. Any circulated PDF must be regenerable byte-for-byte, because these
documents go to the legislature.

**Snapshot discipline** all reports read from a chosen `as_on_date`, never from "now". This is what
finally makes the numbers in two different reports agree (Q10).

---

## Suggested build order

Sequenced by value delivered per unit of effort, given that ingestion is the hard part.

| Phase | Deliverable | Rationale |
|---|---|---|
| 1 | Importer for the district-wise register + `import_issue` review queue | Operational SoR; everything downstream (R1 emit, R15) depends on it |
| 2 | **R1** District-wise report (emit the same layout) | Round-trip: ingest the register, emit it back; instantly verifiable |
| 3 | **R15** Major projects pack | First generated view: class filter of R1; small (~109 rows), easy to check against today's file |
| 4 | **R2** Scheme abstract | Single page, highest visibility, exercises the status enum |
| 5 | **R3** Monthly review pack | Replaces the Master Sheet layout; proves the snapshot model end to end |
| 6 | **R9**, **R10** Stalled + delay reports | First outputs Excel could never produce — this is what sells the system |
| 7 | **R5**, **R4** Funder formats + Vidhan Sabha | Collapses 8 duplicate workbooks into one parameterised definition |
| 8 | **R11**, **R12** Cash flow + agency performance | Needs 2–3 accumulated snapshots to be meaningful |
| 9 | **R7**, **R8**, **R6** Hindi + department reports | Localisation work is self-contained and can run in parallel |
| 10 | **R13**, **R14** S-curve + blocker analysis | Needs 6+ months of snapshot history for real trend value |

Phases 1–3 replicate the operational chain (ingest district-wise, emit it, emit Major projects).
Phase 5 is the Master Sheet layout. Phase 6 is where the system starts doing things the
spreadsheets cannot, and it should not be deferred any later than that.
