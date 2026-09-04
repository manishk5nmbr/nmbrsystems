# BMSICL Report Generation — Data Inventory

What is actually inside the 24 Excel workbooks in `docs/` (main files) and `docs/reports/`
(derived reports), and what that implies for the report-generation system. This file is the
intended **input to the architecture decision**.

- Source of record lives in `docs/`; derived reports live in `docs/reports/`; this analysis lives in `analysis/`
- Generated with `tools/inspect_workbooks.py` (full mechanical dump: `generated/_raw_inventory.md`)
- Cross-checks from `tools/analyze_domain.py` and `tools/check_overlaps.py` (output: `generated/_analysis.txt`)
- Snapshot date of source data: district-wise register is 29-07-2026; master sheet is "as on 15-05-2026"; other files range 2022-11 to 2026-07

---

## 1. The headline finding

Every one of the 24 workbooks is a **different projection of one single entity**: a *construction
project at a health (or agriculture) facility*, tracked through a procurement-and-progress
lifecycle. Nothing here is genuinely relational. There are no joins, no keys, no lookups across
files. Each file is a hand-maintained, re-typed view of the same underlying rows.

| Measure | Value |
|---|---|
| Workbooks | 24 |
| Worksheets | 197 |
| Rows in `Master Sheet` (all 21 sheets) | 9,573 |
| ...of which are a stale duplicate sheet (`HW`) | 4,103 |
| **Distinct project rows in the master sheet** | **~5,470** |
| Rows in `District wise report` (38 populated sheets) | 6,955 |
| Distinct districts (should be 38) | 39 canonical / **56 raw spellings** |
| Distinct contractors/agencies | 368 raw strings |
| Distinct `Source of Fund` values (should be ~9) | 13 raw |
| Distinct `Name of Project` values | 60 raw |

The single most important consequence: **one project register, many rendered reports.** The
operational register HQ actually maintains is the district-wise file; most other workbooks are
filters and regroupings of those rows and should never be typed by a human again.

**Operational lineage (confirmed):**

```
District wise report-29.07.2026.xlsx     ← operational master (38 district sheets, ~6,700 rows)
        │  filter to the closed “major” class list (~109 works)
        │  regroup by facility class (not by district)
        │  reshape columns + leading counter block
        ▼
Major projects (1).xlsx                  ← generated view (8 class sheets)
```

`Master Sheet-15-05-2026` is a **parallel layout** of the same entity (facility-type sheets, full
review row with tender dates, fund forecast, and `LAG()` deltas), dated two months earlier. It is
not the parent of `Major projects`. Do not generate Major projects from the Master Sheet.

---

## 2. The canonical row ("the review row")

The `Master Sheet` uses one recurring ~33–39 column layout across its sheets. Header is on
**row 2**, title/as-on-date on row 1, data from row 3. Reproduced here because it is the de facto
schema of the whole organisation:

| Group | Columns as they appear in Excel |
|---|---|
| Identity / location | `Sl. No.`, `District Name`, `Vidhan Sabha`, `Block`, `Location` |
| Classification | `Name of Project`, `Source of Fund` |
| Approval | `A. A Amount (In Cr.)` — *or* `(In Lakh)` depending on sheet |
| Tender lifecycle | `Tender` → merged 4-cell group: `NIT Publish Date`, `TEC Completed`, `Financial Complete`, `LoA Issued` |
| Contract | `Name of Agency`, `Agreement Amount (Cr.)`, `Agreement Done & Work order Issued Date`, `Date of Start`, `Duration In Month`, `Date of Completion` |
| Current progress | `Progress as on 15-05-2026` → merged 2-cell group: `Physical (%)`, `Financial (%)` |
| Money spent | `Financial expenditure incurred (in Cr.)`, `Upto Date fund required in this month` |
| Prior progress | `Progress as on 20/04/26` → merged 2-cell group: `Physical (%)`, `Financial (%)` |
| Delta | `Difference since last review` → merged 2-cell group: `Physical (%)`, `Financial (%)` — *formula* `=S-W`, `=T-X` |
| Cash-flow forecast | `Fund requirement for June'26` … `December'26` (7 rolling monthly columns) |
| Narrative | `Current Status`, `Remarks` |
| Forecast | `Expected date of Completion` |
| Mostly-unused tail | `Land Issue Details`, `Bill Amount Submitted in (HQ)`, `Date of Bill Submitted` |

Three structural facts to design around:

1. **Two-row merged headers.** `Tender`, `Progress as on …`, `Difference since last review` are
   single header cells spanning 2–4 columns, with the real labels in the row beneath. Any importer
   must handle this; naive `pandas.read_excel` produces `Unnamed: 10`, `Unnamed: 11`, …
2. **The "as on" date is baked into the column name.** `Progress as on 15-05-2026` and
   `Progress as on 20/04/26` are *data encoded as schema*. Next month someone renames the header
   and hand-copies values leftward. This is the core thing to model properly (see §3 of
   `DATA_MODEL.md`).
3. **Column order is not stable between sheets.** `HWC` and `HW` hold the same 4,103 rows but their
   columns are offset by one from column 9 onward, because a column was inserted in one copy only.
   Import must map **by header text**, never by position.

---

## 3. File-by-file inventory

On disk: **SoR files stay in `docs/`** except the operational register
`docs/reports/District wise report-29.07.2026.xlsx`; everything else in `docs/reports/` is a view.

Role legend — **SoR** = system of record (real input) · **View** = derived, should be generated ·
**Snapshot** = frozen point-in-time copy · **Stale** = superseded duplicate.

### 3.1 System of record

#### `District wise report-29.07.2026.xlsx` — 2.1 MB, 39 sheets, ~6,700 project rows — **Operational SoR**

One sheet per district, plus an empty `Sheet40`. This is the **live all-district project register**
— the file at the top of the reporting chain. `Major projects (1).xlsx` is generated from it.

17 columns (header on row 2). Narrower than the Master Sheet review row: no tender group, duration,
prior-progress, delta, or fund-forecast columns.

```
Sl. No. | District Name | Vidhan Sabha | Block | Location | Name of Project | Source of Fund
| A. A Amount(Cr) | Name of Agency | Agreement Amount (Cr.) | Date of Start | Date of Completion
| Physical (%) Progress | Financial (%) Progress | Current Status | Remarks | Expected date of Completion
```

Dated 29-07-2026 — two months after the Master Sheet. Sheet name `Muzafffarpur` is misspelled
(three f's). The software must **ingest** this file as the operational register, and must also be
able to **emit** this exact layout (R1) from the store.

#### `Master Sheet-15-05-2026 (1).xlsx` — 2.7 MB, 21 sheets, ~5,470 projects — **SoR (review pack)**

One sheet per facility type / scheme. This is the **monthly review layout**: the full review row
(tender dates, fund forecast, prior progress, computed delta). It is *not* the parent of
`Major projects` — that extract is generated from the district-wise register (§3.2).

| Sheet | Rows | A/A unit | Notes |
|---|---:|---|---|
| `GMCH(GoI)` | 8 | Cr | Govt Medical College, centrally sponsored |
| `GMCH(GoB)` | 26 | Cr | Govt Medical College, state; includes PMCH redevelopment (₹5,540 Cr) |
| `Model Hospital` | 4 | Cr | |
| `MCH(Mother & Child Hospital)` | 4 | Cr | |
| `Miscellaneous` | 12 | Cr | One-off majors: LNJPN, IGIMS 1200-bed, Endocrinology, AIIMS Dharmshala |
| `7 Nishchay` | 19 | Cr | ANM/GNM/Paramedical/B.Sc Nursing/Pharmacy colleges. **Reduced 25-col layout** (no Vidhan Sabha/Block, no tender group) |
| `Sub-Divisional Hospital` | 5 | Cr | |
| `Drug ware House` | 44 | Cr | Regional (6) + District (38) |
| `Drug Control Office` | 11 | — | **Hidden sheet.** Own 15-col layout, amounts in Lakh, several rows say "combined with Model Hospital" (double-counting risk) |
| `UHWC` | 204 | Lakh | Urban HWC. Still pre-tender; 205 `CONCATENATE()` formulas building display labels |
| `Sub Divisional Agriculture` | 62 | Lakh | Agriculture Dept, not health |
| `Ayush` | 10 | Cr | |
| `UPHC` | 12 | Lakh | |
| `CHC` | 89 | Cr | |
| `APHC` | 281 | Cr | |
| `HWC` | 4,103 | Cr | **The bulk of the portfolio** |
| `PMJVK` | 17 | Lakh | Minority-affairs scheme |
| `CCB` | 38 | Cr | Critical Care Blocks, 50 & 100 bedded |
| `HW` | 4,103 | Cr | **STALE — byte-for-byte the same rows as `HWC`, columns shifted by one. Delete.** |
| `Agriculture B. Wall` | 46 | — | Boundary walls, priced per-metre not per-unit |
| `BPHU-475` | 475 | Cr | Block Public Health Units |

#### `1318_1335 & 1284 Coventional HWC.xlsx` — 1,318 + 1,284 rows — **SoR (partial)**

Conventional (masonry) HWC, as opposed to pre-fab. Has a **finer location grain than the master
sheet** — includes `Panchayat` and `Name of HSC`, which the master sheet's single `Location` column
flattens away. Also uses `Programme` instead of `Source of Fund`, and combines
`Date of Start/ Date of Completion` into one text cell.

### 3.2 Derived views that are re-typed by hand

#### `Major projects (1).xlsx` — 8 sheets, ~109 works — **View, generated from District-wise**

Not a separate source. HQ filters the district-wise register to a **closed class list** of large
works, regroups those rows from 38 district sheets into 8 class sheets, and reshapes the columns.
That is the whole file.

| Sheet | Detail rows | Typical district-wise `Name of Project` |
|---|---:|---|
| `Medical College.(GOI)` | 8 | `GMCH (GoI)`, `{District} (300/500 Bedded hospital)` |
| `Medical College.(GOB)` | 14 | `GMCH (GoB)`, `Govt. Medical College, …`, `Dental College`, `PMCH`, `IGIMS`, `Lohia Medical College`, `Redevelopment of Darbhanga Medical College` |
| `Model Hospital` | 23 | `Model Hospital`, `Model Hospital, {place}`, `Model Hospital With Ayush Ward` |
| `MCH` | 24 | `MCH`, `JLNMCH`, `SKMCH`, `ANMMCH`, `NMCH`, `DMCH`, `District Hospital` (MCH wing) |
| `SDH` | 19 | `SDH`, `SDH, {place}` |
| `Other Major Projects` | 12 | named unique works (Swasth Bhawan, hostels, Mental Hospital, LNJPN, Dharmshala, Endocrinology, Civil Surgeon Office, BUHS) |
| `Ayurvedic College` | 5 | Ayurvedic / Homeopathic college + related hostel |
| `Sadar Hospital` | 3 | `100 Beded Sadar Hospital`, `150 Bed Sadar Hospital` |

Each sheet leads with a `Total Sanctioned / Completed / Progress` counter block (header then sits
on row 6–8). Rows are also tagged `North` / `South` / `Phase-I`.

This is **not** a pure column subset of district-wise. Generation needs:

1. A `major_project_class` on `facility_type` (or an explicit mapping table). `Sadar Hospital` and
   `District Hospital` appear on more than one sheet; name-string matching is not enough.
2. Column reshape: `Name of Project` + `Location` → `Project Details`; start and completion dates
   concatenated; `Current Status` → `Physical Status with %age.`
3. Extra columns that **district-wise does not carry**: `Revised AA` / `Revised TS`,
   `Financial Expenses (Rs. in Cr)`, `EOT`, `Inaugurated/Stone Laying`, `Action taken`,
   `Fund Received`, `Target date of completion`, `North/South`. Today those values live only in
   this workbook (or in Master Sheet / free-text remarks). The generator fills them from stored
   fields where they exist; otherwise they stay blank until ingested from this file or typed in
   the app.

#### `Abstract (1).xlsx` — 1 sheet — **View**

Portfolio-wide summary: one row per scheme, with the count of projects in each status bucket.
Status buckets here are the closest thing to an official controlled vocabulary:

`Complete` · `Progress` · `Tender/Retender` · `Land issue` · `Work not started` · `Dropped` ·
`LOA/Ag.` · `Other` (+ `Other's Remark` free text)

Also carries `Nos of Project Approved`, `Total Cost (Approx)`, `Unit Cost (In Cr)`. Dated
22.05.2026 — a week after the master sheet.

#### `Vidhan Sabha (WIP_NS) projects.xlsx` — 7 sheets — **View + Snapshot**

The clearest evidence of the monthly copy-paste habit: `Abstract August`, `Abstract October`,
`Abstract January-26`, `Abstract March`, `Abstract April-26` are **five snapshots of the same
report**, each a new sheet. Columns:

`Total Approved` · `Total Working Unit` · `Work in progress` · `Work not started` · `Completed` ·
`Tender` · `Land Issue` · `To be Dropped` · `Dropped`

Note this vocabulary is *not* the same as `Abstract (1).xlsx` — it splits `To be Dropped` from
`Dropped` and has no `LOA/Ag.` bucket. Sheets `November-25` and `January-26` are detail listings
(394 rows) with `Inaugurated/Stone Laying` and `EOT Granted` columns not present anywhere else,
plus 199 `CONCATENATE()` formulas gluing "CHC {village} Block- {block} Assembly Name- {ac}"
display strings.

#### Funder-format extracts — **View**

Four workbooks reshape the portfolio into the compact 12–13 column layout that funding agencies
demand. They are near-identical to each other in schema:

```
Sl. No. | Name of Project | Village | Block | District | Name of Scheme | A/A Amount
| DPR Amount | Agreement amount | Financial Expenditure | Project Completed
| If not completed, expected date of completion | Remarks
```

| File | Sheets | Scope |
|---|---|---|
| `XV-FC-SHS Format.xlsx` / `XV-FC.xlsx` | 7 each | 15th Finance Commission: 317-BPHU, 36/49/54 CHC, 117-APHC, HWC 235 VS, HWC 1781 |
| `PM-ABHIM Projects-SHS Format.xlsx` (+`(1)`) | 5 | 1604 HWC Pre-Fab, 819 HWC, 158 BPHU, 38 CCB, 125 VS |
| `NHM Project-SHS Format.xlsx` / `NHM Project.xlsx` | 11 each | Model Hospitals, MCH, TB centre, labour-room renovation |
| `SHS PROJECTS TILL DATE..xlsx` (+`(1)`) | 17 | State Health Society: CHC/APHC/UHWC/HSC, staff quarters, trauma centre, MNCU, DEIC, skill centre, blood bank |

Note `DPR Amount` exists **only** in this format — it is a genuine field the master sheet lacks.

#### Department / scheme-specific extracts — **View**

| File | Content |
|---|---|
| `ECRP II.xlsx` | Emergency COVID Response Package II — 8 sheets. Abstract does real arithmetic: `=C*D` (count × unit cost) and `=N*(F+G)`. Pre-fab field hospitals, PICUs, MGPS (256 units), ICUs |
| `7-Nischay Yojna Latest.xlsx` | 6 sheets. **Abstract is in Hindi encoded in the legacy Kruti Dev font** (bytes read as `fcgkj fpfdRlk lsok,¡`, not Unicode Devanagari) |
| `Major projects (1).xlsx` | **Generated from the district-wise register.** 8 sheets, one per major-project class (~109 works). Filter + regroup, not a separate source. See §3.2 |
| `Agriculture Department.xlsx` | 2 sheets — and both are **identical**: `Sub Divisional Agriculture Offi` and `Boundary Wall ` have the same 46 rows |
| `Ayush.xlsx` | 20 rows. Header on **row 7** — rows 1–6 are a `Total Sanctioned / Completed / Progress` counter block |
| `PMJVK Yojana (MSDP).xlsx` | 3 sheets: 19 CHC, 29 APHC, 90 HWC |
| `New Projects .xlsx` | 6 sheets. `232 HSC (SHS)` puts the status summary in the *header rows* (`Total Projects / Tender Finalised / Work in progress / Land Issue / Work Not Started`) above the detail |
| `Drug ware House.xlsx`, `Drug control office.xlsx` | Single-sheet extracts of the corresponding master sheets |
| `2. Progress Report of Health Dept. Projects 24.11.2022.xlsx` | **Snapshot, 2022.** 9 sheets. Uses an *older, different* schema — `Project Details`, `Physical Status with %age.`, `Financial Expenses (Rs. in Lakh)`. Historical reference only |

### 3.3 Duplicate files to resolve before any import

Same logical document, different bytes — nobody knows which is current:

| Pair | Status |
|---|---|
| `Drug ware House.xlsx` vs `Drug ware House (1).xlsx` | differing content |
| `PM-ABHIM Projects-SHS Format.xlsx` vs `… (1).xlsx` | differing content |
| `SHS PROJECTS TILL DATE..xlsx` vs `… (1).xlsx` | differing content |
| `XV-FC.xlsx` vs `XV-FC-SHS Format.xlsx` | overlapping; `XV-FC` has an extra `49 CHC` sheet |
| `NHM Project.xlsx` vs `NHM Project-SHS Format.xlsx` | overlapping; different sheet sets |
| `Major projects (1).xlsx` vs district-wise GMCH / Model Hospital / SDH / MCH rows | same works; Major projects is the generated extract |
| master `HWC` vs master `HW` | **same 4,103 rows, one is stale** |

---

## 4. Data quality register

These are the problems the software has to solve. Each is measured, not guessed.

### Q1 — District names: 56 spellings for 38 districts
`Purnea`/`Purnia` (144/154 rows — an almost perfect 50/50 split, so neither is "the typo") ·
`Gaya`/`Gaya Ji`/`Gaya ji` · `Kaimur`/`Kaimur (Bhabua)`/`Kamiur` · `East Champaran`/`East Chamaparan`/`East champaran` ·
`Jehanabad`/`Jahanabad`/`jehanabad.` · `Muzaffarpur`/`Muzzafarpur` · `Saharsa`/`Saharsha` · `Bhojpur`/`Bhojpur.` ·
plus case-only variants (`saran`/`Saran`, `siwan`/`Siwan`, `vaishali`/`Vaishali`, `sheikhpura`/`Sheikhpura`,
`west champaran`) and **22 rows with district literally `"ar"`**.

Any district-wise total computed today is wrong. Needs a district master table with an alias map.

### Q2 — Percentages are stored on two different scales *in the same column*
`Progress as on 15-05-2026 / Physical (%)`:

| Sheet | 0–1 scale | 0–100 scale |
|---|---:|---:|
| `HWC` | 147 | 591 |
| `CHC` | 5 | 77 |
| `APHC` | 2 | 44 |
| `GMCH(GoB)` | 7 | 1 |
| `Miscellaneous` | 9 | 1 |
| `7 Nishchay` | 19 | 0 |
| `GMCH(GoI)` | 0 | 8 |
| `Sub Divisional Agriculture` | 0 | 44 |

A row at `0.85` may mean 85% or 0.85%. Cell number-format is the only disambiguator and it is
inconsistent. **Every average or roll-up over these columns is currently unreliable.** Import needs
an explicit normalisation rule plus a flagged-for-review queue.

### Q3 — Numeric fields contain prose
`A. A Amount(Cr)` = `"349.78 (A/A Received- 629.18)"` · `Agreement Amount (Cr.)` =
`"5538.12 17.02.2021"` (amount and date in one cell), `"Work allotted in package"`,
`"1,27,75,379.00 (Package)"` · `Financial expenditure incurred (in Cr.)` = `"130.16CR"`, `"nil"`,
`"241.24 Cr."`, `"mentioned in Model Hospital sheet."` · `Upto Date fund required` = `"57 lac"`,
`"9.12 cr (combined with para )"`. Requires a parse-with-residual strategy: extract the number,
keep the original string, flag anything ambiguous.

### Q4 — Mixed units without a unit column
`A/A Amount` is **Cr** on 15 master sheets and **Lakh** on 4 (`UHWC`, `Sub Divisional Agriculture`,
`UPHC`, `PMJVK`), knowable only from the header text. `Agriculture B. Wall` is priced *per metre*
(`Boundary Wall- Rs. 5015.00/metre & Gate - 2.14 Lakh /metre`) so it has no per-unit A/A at all.
Store every money value in a single base unit with an explicit currency/scale field.

### Q5 — Dates are not dates
The same column mixes real Excel serials with `28.02.2019`, `1-13-2020`, `30.09.2026`,
`24-12-2026`, and `"Expected Date of Completion 31.05.2026"`. `1-13-2020` and `9-13-2024` are
unambiguously M-D-Y; others are D.M.Y. Two cells in `District wise report` hold serial `6690122`,
which is outside Excel's valid date range and reads as an error. Needs a tolerant multi-format
parser with an explicit ambiguity flag.

### Q6 — Status is free text, not an enum
`XV-FC-SHS Format / 317-BPHU` `Physical Progress` has **23 distinct values for 317 rows**:
`In Tender` (260), `Roof Slab Casted 40%`, `Plaster work in progress 65%`, `Brick work 30%`,
`Layout 1%`, `land not available`, `Tie beam work in pogress(20%)` (sic)…

`CHC XV 54` `Project Completed` has **14 distinct values** where a boolean was intended:
`no`/`No`/`NO`/`Not Completed` · `yes`/`Completed`/`completed`/`Completed & Handover` ·
`work in progress`/`WIP`/`1st floor brickwork in progress`/`Finishing work in progress 80%`.

Note the column conflates *stage* (`In Tender`, `Layout`, `Roof Slab`, `Plaster`) with *percentage*
with *blocker* (`land not available`). The model must split these into separate fields.

### Q7 — Two different status vocabularies
`Abstract (1).xlsx` uses `Complete / Progress / Tender-Retender / Land issue / Work not started /
Dropped / LOA-Ag. / Other`. `Vidhan Sabha` abstracts use `Work in progress / Work not started /
Completed / Tender / Land Issue / To be Dropped / Dropped`, plus `Total Working Unit` distinct from
`Total Approved`. Funder formats use a third: `Tender Floated / Tender finalised / Completed /
In Progress / Work not started / LoA-Agreement / In Tender-Retender / Land Issue-NoC awaited`.
One canonical status enum is needed, with per-report display mappings.

### Q8 — No stable project identifier
`Sl. No.` restarts at 1 in every sheet, so it is a row number, not a key. The only candidate
natural key is `(district, block, location, project type)` — and that has **135 duplicate keys
within the `HWC` sheet alone** (e.g. two rows both `begusarai | birpur | village - jagdar`).
Whether those are genuinely two projects or double entries cannot be determined from the data.
**This needs a decision from BMSICL before import**, and the system must mint and persist its own
stable project ID afterwards.

### Q9 — Known double-counting
`Drug Control Office` rows carry `"Combined with Model Hospital"` / `"mentioned in Model Hospital
sheet."` in their amount fields — the same construction is counted in two sheets.
`Abstract (1)` remarks flag `*Name repeated (CHC Manigachi)`; `XV-FC` remarks flag
`1(Manigachi, Darbhanga)- Repeated in VS`. Reconciliation between scheme buckets is a real,
already-recognised problem.

### Q10 — Reporting lag between files
Master sheet 15-05-2026 · `Abstract (1)` 22-05-2026 · `NHM Project` 18-07-2026 ·
`District wise report` 29-07-2026 · `Vidhan Sabha` sheets Aug-25 through Apr-26 ·
`2. Progress Report` Nov-2022. No two files agree on an as-on date, so today the same project
legitimately shows different progress figures in different reports.

### Q11 — Major projects has columns the district-wise register does not
`Major projects (1).xlsx` is generated from district-wise, but also carries `Revised TS`,
`Financial Expenses`, `EOT`, `Inaugurated/Stone Laying`, `Action taken`, and `North/South`.
Those values cannot be filled from the 17 district-wise columns. Either they are typed only
in the Major projects file (and must be ingested from it), or they stay blank on generate.

---

## 5. What this implies for the architecture

Five conclusions that follow directly from the above.

1. **One normalised store, many rendered reports.** The operational register is the district-wise
   file. Nearly every other workbook is a filter + projection + group-by over those rows.
   `Major projects` is the first such generated view (class filter, not district group-by).
   Build one `project` table, one snapshot table, and a report layer. Do not model 24 files.

2. **Progress must be an append-only time series, not columns.** The
   `Progress as on X` / `Progress as on Y` / `Difference since last review` triple is the manual
   version of `LAG()` over a snapshot table. Get this right and the monthly review pack,
   the movers/no-movement report, and the S-curve all fall out for free. Get it wrong and the
   software just automates the copy-paste.

3. **Ingestion is the hard part, not reporting.** Given Q1–Q9, the importer needs: header-text
   column mapping (not positional), two-row merged-header handling, per-sheet unit resolution,
   tolerant number/date parsing that preserves the original string, alias-based district
   canonicalisation, and a human review queue for anything ambiguous. Budget most of the effort
   here.

4. **Excel stays the interface at both ends.** Input arrives as these workbooks and the required
   outputs are formatted Excel/PDF in shapes officials already recognise (§3.2). A web app that
   cannot emit the exact `District wise report` and `Major projects` layouts will not be adopted.
   `openpyxl` writing from templates is the pragmatic route.

5. **Hindi output is a requirement, not a nice-to-have.** The 7-Nischay abstract is submitted in
   Hindi. It is currently Kruti Dev legacy encoding, so the system needs Unicode Devanagari with
   a Kruti Dev transliteration path for backward compatibility, and bilingual scheme/status labels.

Open questions for BMSICL, in priority order:

1. Are the 135 duplicate `(district, block, location)` keys in `HWC` real distinct projects?
2. Is `HW` safe to delete, and which of each duplicate-file pair in §3.3 is authoritative?
3. For `Progress as on 15-05-2026 / Physical (%)`, which rows are 0–1 and which are 0–100?
4. Which of the three status vocabularies (Q7) should become canonical?
5. Do `Panchayat` and `Name of HSC` (from the Conventional HWC file) need to be first-class
   location fields, or is the master sheet's flattened `Location` sufficient?
6. Should `Drug Control Office` rows combined into Model Hospital be counted as separate projects
   with zero cost, or as attributes of the parent project?
7. For `Major projects`, which extra columns (Revised TS, Financial Expenses, EOT, Inaugurated)
   should be ingested from that workbook vs left blank when generating from district-wise alone
   (Q11)?
