# GPMS Schema Requirements

Derived from `gpms-software.pdf` — BMSICL Government Project Management System UI walkthrough.

## Purpose

This document defines the database tables and columns required to revamp the BMSICL GPMS application. It maps each UI screen in the PDF to persistent storage, including master data, project lifecycle stages, execution tracking, and supporting modules.

---

## Project Lifecycle (Workflow States)

Projects move through these stages. The `projects.current_status` field should reflect the active stage; each stage has its own detail table (1:1 or 1:N with `projects`).

| Order | Stage | UI label / action button | Detail table |
|-------|-------|--------------------------|--------------|
| 1 | Project registration | CREATE / Project Details List | `projects`, `project_images` |
| 2 | BOQ upload | UPLOAD BOQ | `estimations`, `estimation_items` |
| 3 | Administrative approval | ADMINISTRATIVE APPROVAL DETAILS | `administrative_approvals` |
| 4 | DPR | GENERATE DPR DETAILS | `dpr_details` |
| 5 | NIT | (within project detail form) | `nit_details` |
| 6 | LOA | GENERATE LOA DETAILS | `loa_details` |
| 7 | Agreement | GENERATE AGREEMENT DETAILS | `agreement_details` |
| 8 | Technical sanction | GENERATE TS DETAILS | `technical_sanctions` |
| 9 | Work order | GENERATE WORK ORDER DETAILS | `work_orders` |
| 10 | Work start | WORK START | `work_start_details` |
| 11 | Execution | Work Tracker / Progress | `boq_items`, `progress_updates`, `progress_images` |
| 12 | Billing | GENERATED BILL / Bills List | `bills`, `bill_additions`, `bill_deductions` |
| 13 | Field reports | FR module | `field_reports` |
| 14 | Hindrances | Hindrance Register | `hindrance_registers` |

Additional navigation modules (Images Gallery, Documents, Milestone, FIT) can use shared `project_documents` / `project_milestones` tables (see below).

---

## Master / Reference Tables

### `district_works`

District-level work programs (dropdown: e.g. `Patna (ULB)`, `PATNA (ELECT)`).

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `code` | VARCHAR(50) | UNIQUE, NOT NULL | Short code if needed |
| `name` | VARCHAR(255) | NOT NULL | Display name |
| `is_active` | BOOLEAN | DEFAULT TRUE | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `districts`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `name` | VARCHAR(255) | UNIQUE, NOT NULL | e.g. `PATNA` |
| `is_active` | BOOLEAN | DEFAULT TRUE | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `assembly_segments`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `district_id` | BIGINT | FK → `districts`, NOT NULL | |
| `name` | VARCHAR(255) | NOT NULL | e.g. `Bakhtiyarpur` |
| `is_active` | BOOLEAN | DEFAULT TRUE | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `blocks`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `district_id` | BIGINT | FK → `districts`, NOT NULL | |
| `name` | VARCHAR(255) | NOT NULL | e.g. `patna sadar` |
| `is_active` | BOOLEAN | DEFAULT TRUE | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `main_categories`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `name` | VARCHAR(100) | UNIQUE, NOT NULL | e.g. `A&M` |
| `is_active` | BOOLEAN | DEFAULT TRUE | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `work_names`

Predefined work/project names per district works (managed via “Project Name Save” modal with CHECK + SAVE).

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `district_work_id` | BIGINT | FK → `district_works`, NOT NULL | |
| `name` | VARCHAR(500) | NOT NULL | e.g. `CONSTRUCTION OF HWC` |
| `is_active` | BOOLEAN | DEFAULT TRUE | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

**Unique:** `(district_work_id, name)`

### `contractors`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `code` | VARCHAR(50) | UNIQUE | e.g. `ULE1031` |
| `name` | VARCHAR(255) | NOT NULL | e.g. `BMSICL Contractor`, `Shiva Consultancy Services (P) Ltd.` |
| `is_active` | BOOLEAN | DEFAULT TRUE | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `departments`

Used in Work Tracker (`Department Name` column, e.g. `Patna`).

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `name` | VARCHAR(255) | UNIQUE, NOT NULL | |
| `district_id` | BIGINT | FK → `districts`, NULL | Optional link |
| `is_active` | BOOLEAN | DEFAULT TRUE | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

---

## Core Project Tables

### `projects`

Central entity. List views show: Project ID, Project Name, TA Amount / BOQ Amount, Status, Date and Time.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | Internal ID |
| `project_code` | VARCHAR(50) | UNIQUE, NOT NULL | Business key, e.g. `MPL/1492/2023-27`, `WPU/1652/2023-27` |
| `district_work_id` | BIGINT | FK → `district_works`, NOT NULL | Mandatory on create |
| `work_name_id` | BIGINT | FK → `work_names`, NULL | Selected work name |
| `project_name` | VARCHAR(500) | NOT NULL | May mirror `work_names.name` or override |
| `main_category_id` | BIGINT | FK → `main_categories`, NOT NULL | Mandatory |
| `ta_amount` | DECIMAL(18,2) | NOT NULL | Technical Approval amount at registration |
| `boq_amount` | DECIMAL(18,2) | NULL | Populated after BOQ upload; shown in PROJECT INFO List |
| `locality` | VARCHAR(255) | NULL | |
| `district_id` | BIGINT | FK → `districts`, NOT NULL | Mandatory |
| `assembly_segment_id` | BIGINT | FK → `assembly_segments`, NULL | |
| `block_id` | BIGINT | FK → `blocks`, NULL | |
| `village_panchayat` | TEXT | NULL | |
| `gps_address` | TEXT | NULL | From map / GPS |
| `latitude` | DECIMAL(10,7) | NULL | From map marker |
| `longitude` | DECIMAL(10,7) | NULL | From map marker |
| `department_id` | BIGINT | FK → `departments`, NULL | For tracker display |
| `current_status` | VARCHAR(50) | NOT NULL | Workflow enum (see lifecycle table) |
| `physical_progress_percent` | DECIMAL(5,2) | DEFAULT 0 | Aggregate; gauge on tracker |
| `financial_progress_percent` | DECIMAL(5,2) | DEFAULT 0 | Aggregate; gauge on tracker |
| `main_document_s3_key` | VARCHAR(500) | NULL | Registration document; max 25 MB |
| `created_by_id` | BIGINT | FK → `users`, NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | Shown as “Date and Time” in lists |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

**File constraints (registration):** single document max 25 MB; images see `project_images`.

### `project_images`

Multiple images at project creation (JPG, JPEG, PNG; max 20 files; UI notes 10 MB per file on one screen and 50 MB total on another — enforce in app layer).

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `s3_key` | VARCHAR(500) | NOT NULL | |
| `file_name` | VARCHAR(255) | NULL | |
| `file_size_bytes` | BIGINT | NULL | |
| `uploaded_at` | TIMESTAMPTZ | NOT NULL | |

### `project_documents`

Generic document store for Documents gallery and stage-specific uploads not covered by dedicated tables.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `document_type` | VARCHAR(50) | NOT NULL | e.g. `registration`, `boq_support`, `milestone`, `other` |
| `title` | VARCHAR(255) | NULL | |
| `s3_key` | VARCHAR(500) | NOT NULL | |
| `file_name` | VARCHAR(255) | NULL | |
| `file_size_bytes` | BIGINT | NULL | |
| `uploaded_by_id` | BIGINT | FK → `users`, NULL | |
| `uploaded_at` | TIMESTAMPTZ | NOT NULL | |

---

## Pre-Construction Stage Tables

### `estimations`

“Create Detailed Estimation” — BOQ spreadsheet upload.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, UNIQUE, NOT NULL | One active estimation per project (or allow history) |
| `boq_file_s3_key` | VARCHAR(500) | NULL | Source .xls / .xlsx / .csv |
| `total_boq_value` | DECIMAL(18,2) | NOT NULL | “Total BOQ Value” / Total row |
| `supporting_document_s3_key` | VARCHAR(500) | NULL | Bottom document upload |
| `status` | VARCHAR(30) | NOT NULL | `draft`, `confirmed`, `submitted` |
| `submitted_at` | TIMESTAMPTZ | NULL | SAVE & SEND |
| `created_by_id` | BIGINT | FK → `users`, NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `estimation_items`

Line items parsed from uploaded BOQ.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `estimation_id` | BIGINT | FK → `estimations`, NOT NULL | |
| `serial_number` | INTEGER | NOT NULL | SNo |
| `item_type` | VARCHAR(100) | NULL | Type Of Item |
| `sor_code` | VARCHAR(100) | NULL | SOR code if present |
| `description` | TEXT | NOT NULL | Description of Item |
| `quantity` | DECIMAL(18,4) | NOT NULL | Qty |
| `rate` | DECIMAL(18,4) | NOT NULL | Rate |
| `uom` | VARCHAR(50) | NOT NULL | Unit of Measurement |
| `amount` | DECIMAL(18,2) | NOT NULL | Qty × Rate or imported |

### `administrative_approvals`

“Administrative Approval Details” form.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `approval_number` | VARCHAR(100) | NOT NULL | e.g. `22/556`, `25/556` |
| `amount` | DECIMAL(18,2) | NOT NULL | Mandatory |
| `approval_date` | DATE | NOT NULL | Mandatory |
| `document_s3_key` | VARCHAR(500) | NULL | Approval letter upload |
| `status` | VARCHAR(30) | NOT NULL | `draft`, `submitted` |
| `submitted_at` | TIMESTAMPTZ | NULL | |
| `created_by_id` | BIGINT | FK → `users`, NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `dpr_details`

“Detailed Project Report Details” (DPR).

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `dpr_amount` | DECIMAL(18,2) | NOT NULL | Mandatory |
| `dpr_date` | DATE | NOT NULL | Mandatory |
| `document_s3_key` | VARCHAR(500) | NULL | |
| `status` | VARCHAR(30) | NOT NULL | `draft`, `submitted` |
| `submitted_at` | TIMESTAMPTZ | NULL | |
| `created_by_id` | BIGINT | FK → `users`, NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `nit_details`

Notice Inviting Tender.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `nit_number` | VARCHAR(100) | NOT NULL | e.g. `NIT/1/2424`, `MUM/2024` |
| `boq_amount` | DECIMAL(18,2) | NOT NULL | |
| `nit_date` | DATE | NOT NULL | |
| `document_s3_key` | VARCHAR(500) | NULL | |
| `status` | VARCHAR(30) | NOT NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `loa_details`

Letter of Acceptance.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `contractor_id` | BIGINT | FK → `contractors`, NOT NULL | |
| `loa_date` | DATE | NOT NULL | |
| `document_s3_key` | VARCHAR(500) | NULL | |
| `status` | VARCHAR(30) | NOT NULL | |
| `submitted_at` | TIMESTAMPTZ | NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `agreement_details`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `agreement_amount` | DECIMAL(18,2) | NOT NULL | Mandatory |
| `agreement_date` | DATE | NOT NULL | Mandatory |
| `document_s3_key` | VARCHAR(500) | NULL | Max 25 MB in UI |
| `status` | VARCHAR(30) | NOT NULL | |
| `submitted_at` | TIMESTAMPTZ | NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `technical_sanctions`

TS Details.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `ts_amount` | DECIMAL(18,2) | NOT NULL | |
| `ts_date` | DATE | NOT NULL | |
| `document_s3_key` | VARCHAR(500) | NULL | |
| `status` | VARCHAR(30) | NOT NULL | |
| `submitted_at` | TIMESTAMPTZ | NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `work_orders`

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `work_order_number` | VARCHAR(100) | NOT NULL | e.g. `BNOD/244` |
| `work_order_date` | DATE | NOT NULL | |
| `is_land_available` | BOOLEAN | NOT NULL | Yes / No radio |
| `document_s3_key` | VARCHAR(500) | NULL | |
| `status` | VARCHAR(30) | NOT NULL | |
| `submitted_at` | TIMESTAMPTZ | NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

**Note:** When `is_land_available = false`, UI still allows work order entry (page 11: “IF LAND IS NOT AVAILABLE”).

---

## Execution / Tracking Tables

### `work_start_details`

“Tender Details” / WORK START — schedule and DLP.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, UNIQUE, NOT NULL | |
| `agreement_amount` | DECIMAL(18,2) | NULL | May mirror agreement |
| `date_of_start` | DATE | NOT NULL | DOS |
| `duration` | INTEGER | NULL | Duration in days or months (define in app) |
| `date_of_completion` | DATE | NOT NULL | DOC |
| `dlp_start_date` | DATE | NULL | Defect Liability Period |
| `dlp_period_months` | INTEGER | NULL | |
| `dlp_end_date` | DATE | NULL | Can be computed |
| `procurement_file_s3_key` | VARCHAR(500) | NULL | e.g. ACTIVE DE spreadsheet |
| `note_title` | TEXT | NULL | e.g. `COMPLETED` |
| `started_at` | TIMESTAMPTZ | NULL | When WORK START confirmed |
| `created_by_id` | BIGINT | FK → `users`, NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `boq_items`

Execution-phase BOQ line items (may be copied from `estimation_items` on work start). Shown in Progress / BOQ tabs.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `boq_item_number` | VARCHAR(50) | NOT NULL | e.g. `BOQ/W001`, `BOQ/1682/1` |
| `description` | TEXT | NULL | |
| `uom` | VARCHAR(50) | NOT NULL | cum, Nos., Sqm, etc. |
| `rate` | DECIMAL(18,4) | NOT NULL | |
| `approved_quantity` | DECIMAL(18,4) | NOT NULL | |
| `approved_amount` | DECIMAL(18,2) | NOT NULL | rate × approved_quantity |
| `estimation_item_id` | BIGINT | FK → `estimation_items`, NULL | Source link |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

**Unique:** `(project_id, boq_item_number)`

### `progress_updates`

“Progress Create” — per BOQ item progress entry.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `boq_item_id` | BIGINT | FK → `boq_items`, NOT NULL | |
| `previous_physical_progress_percent` | DECIMAL(5,2) | NOT NULL | Snapshot before update |
| `entered_progress_percent` | DECIMAL(5,2) | NOT NULL | User input |
| `current_executed_quantity` | DECIMAL(18,4) | NOT NULL | Derived from % |
| `generated_amount` | DECIMAL(18,2) | NOT NULL | Financial value of progress |
| `status` | VARCHAR(30) | NOT NULL | `draft`, `submitted` |
| `submitted_at` | TIMESTAMPTZ | NULL | SAVE & SEND |
| `created_by_id` | BIGINT | FK → `users`, NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `progress_images`

Images attached to a progress update (max 3 files; PNG/JPG/JPEG; max 20 MB per file in progress UI).

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `progress_update_id` | BIGINT | FK → `progress_updates`, NOT NULL | |
| `s3_key` | VARCHAR(500) | NOT NULL | |
| `file_name` | VARCHAR(255) | NULL | |
| `file_size_bytes` | BIGINT | NULL | |
| `uploaded_at` | TIMESTAMPTZ | NOT NULL | |

### `project_milestones`

For Milestone navigation tab (structure inferred; not fully shown in PDF).

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `title` | VARCHAR(255) | NOT NULL | |
| `description` | TEXT | NULL | |
| `target_date` | DATE | NULL | |
| `completed_date` | DATE | NULL | |
| `status` | VARCHAR(30) | NOT NULL | `pending`, `completed` |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

---

## Billing Tables

### `bills`

“Bill Create” and “Bills List”.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `bill_number` | VARCHAR(50) | UNIQUE, NOT NULL | e.g. `BILL/1682/1` |
| `bill_type` | VARCHAR(20) | NOT NULL | `part_bill`, `final_bill` |
| `ra_bill_no` | INTEGER | NULL | Running Account Bill No. |
| `submitted_date` | DATE | NULL | |
| `amount_to_finance_date` | DATE | NULL | Date field with calendar in UI |
| `payment_date` | DATE | NULL | |
| `gross_value` | DECIMAL(18,2) | NOT NULL | |
| `cheque_value` | DECIMAL(18,2) | NULL | |
| `paid_amount` | DECIMAL(18,2) | NULL | Cumulative paid |
| `sum_of_additions` | DECIMAL(18,2) | DEFAULT 0 | |
| `sum_of_deductions` | DECIMAL(18,2) | DEFAULT 0 | |
| `net_payable_amount` | DECIMAL(18,2) | NOT NULL | Gross + additions − deductions |
| `forwarded_to_finance_date` | DATE | NULL | Bills List column |
| `status` | VARCHAR(30) | NOT NULL | `draft`, `saved`, `forwarded` |
| `created_by_id` | BIGINT | FK → `users`, NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `bill_additions`

Dynamic “+” rows on Bill Create.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `bill_id` | BIGINT | FK → `bills`, NOT NULL | |
| `description` | VARCHAR(255) | NULL | |
| `amount` | DECIMAL(18,2) | NOT NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |

### `bill_deductions`

Dynamic “−” rows on Bill Create.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `bill_id` | BIGINT | FK → `bills`, NOT NULL | |
| `description` | VARCHAR(255) | NULL | |
| `amount` | DECIMAL(18,2) | NOT NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |

**Optional link table:** `bill_progress_updates` (M2M) if a bill is generated from selected progress rows via “GENERATED BILL”.

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | BIGINT | PK |
| `bill_id` | BIGINT | FK → `bills`, NOT NULL |
| `progress_update_id` | BIGINT | FK → `progress_updates`, NOT NULL |

---

## Field Report & Hindrance Tables

### `field_reports`

FR module — list shows FR Reference Number, Date & Time, Physical Status.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `reference_number` | VARCHAR(50) | UNIQUE, NOT NULL | Auto-generated FR ref |
| `status` | VARCHAR(50) | NOT NULL | e.g. `INAUGURATED` |
| `physical_status` | VARCHAR(100) | NULL | Shown in list |
| `description` | TEXT | NULL | |
| `document_s3_key` | VARCHAR(500) | NULL | Upload document |
| `reported_at` | TIMESTAMPTZ | NOT NULL | Date & Time in list |
| `created_by_id` | BIGINT | FK → `users`, NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

### `hindrance_registers`

Hindrance Register — create and list.

| Column | Type | Constraints | Notes |
|--------|------|-------------|-------|
| `id` | BIGINT | PK | |
| `project_id` | BIGINT | FK → `projects`, NOT NULL | |
| `reference_number` | VARCHAR(50) | UNIQUE, NOT NULL | e.g. `HR/1338/1` |
| `nature_of_hindrance` | VARCHAR(255) | NOT NULL | e.g. `Land Not Available` |
| `date_of_occurrence` | DATE | NOT NULL | |
| `date_of_clearance` | DATE | NULL | |
| `days_applied_by_agency` | INTEGER | NULL | Extension days requested |
| `days_recommended_by_engineer` | INTEGER | NULL | |
| `overlapping_period` | VARCHAR(100) | NULL | Overlap with other hindrances |
| `remarks` | TEXT | NULL | e.g. `Project Dropped` |
| `created_by_id` | BIGINT | FK → `users`, NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |
| `updated_at` | TIMESTAMPTZ | NOT NULL | |

---

## Authentication (Existing)

The backend already has `authentication.User` extending Django `AbstractUser`. Extend or relate as needed:

| Existing `User` fields | Use in GPMS |
|------------------------|-------------|
| `username`, `email`, `phone_number` | Login / profile |
| `profile_pic_s3_key` | Avatar |
| `created_by_id` / `uploaded_by_id` FKs above | Audit |

**Future tables (not in PDF but implied by UI):**

### `user_departments` or role fields

Work Tracker shows `Employer` (e.g. `Data Entry`) and department in header — may need `role` and `department_id` on User or a separate `user_profiles` table.

---

## Entity Relationship Summary

```
district_works ──< work_names
districts ──< assembly_segments, blocks, departments
district_works, work_names, main_categories, districts, assembly_segments, blocks
    └── projects ──┬── project_images, project_documents
                   ├── estimations ──< estimation_items
                   ├── administrative_approvals
                   ├── dpr_details
                   ├── nit_details
                   ├── loa_details ── contractors
                   ├── agreement_details
                   ├── technical_sanctions
                   ├── work_orders
                   ├── work_start_details
                   ├── boq_items ──< progress_updates ──< progress_images
                   ├── bills ──< bill_additions, bill_deductions
                   ├── field_reports
                   ├── hindrance_registers
                   └── project_milestones
```

---

## `current_status` Enum (Suggested Values)

| Value | Description |
|-------|-------------|
| `registered` | Project created; awaiting BOQ |
| `boq_uploaded` | Estimation saved |
| `boq_submitted` | SAVE & SEND on estimation |
| `admin_approval_pending` | Awaiting admin approval entry |
| `admin_approval_submitted` | |
| `dpr_pending` | GENERATE DPR DETAILS |
| `dpr_submitted` | |
| `nit_recorded` | |
| `loa_pending` | GENERATE LOA DETAILS |
| `loa_submitted` | |
| `agreement_pending` | GENERATE AGREEMENT DETAILS |
| `agreement_submitted` | |
| `ts_pending` | GENERATE TS DETAILS |
| `ts_submitted` | |
| `work_order_pending` | GENERATE WORK ORDER DETAILS |
| `work_order_submitted` | |
| `ready_to_start` | Awaiting WORK START |
| `in_progress` | Work started; tracker active |
| `completed` | Physical progress 100% / node COMPLETED |
| `dropped` | e.g. hindrance remarks “Project Dropped” |

---

## UI-Driven Validation Rules (Application Layer)

| Context | Rule |
|---------|------|
| Project document | Max 25 MB |
| Project images | JPG/JPEG/PNG; max 20 files; per-file / total size per UI variant |
| BOQ upload | .xls, .xlsx, .csv |
| Agreement / work order docs | Max 25 MB |
| Progress images | PNG/JPG/JPEG; max 3 per update; max 20 MB per file |
| Mandatory fields | Marked with `*` in forms: district works, main category, TA amount, district, DPR/Agreement amounts & dates, etc. |
| Currency | INR (₹); use DECIMAL not float |
| Project code format | Prefix + serial + fiscal year, e.g. `MPL/1492/2023-27` — generation logic in service layer |

---

## List View Column Mapping

| Screen | Columns → source |
|--------|------------------|
| Project Details List | S No., Project ID → `project_code`, Project Name → `project_name`, TA Amount → `ta_amount`, Status → `current_status` |
| PROJECT INFO List | Project ID & Name, Date and Time → `created_at`, BOQ AMOUNT → `boq_amount`, Status → action derived from `current_status` |
| Project Start Details List | Project ID & Name, BOQ Amount, Created At |
| Work Tracker | Project ID & Name, Areas → district/block/locality path, Progress % → `physical_progress_percent`, Agreement Amount, Employer → user role, Department Name |
| Progress table | BOQ Item Number, UOM, Rate, Approved Qty/Amount, Previous %, Generated Amount |
| Bills List | Bill Number, Net Bill Amount, Submitted Date, Payment Date, Forwarded TO Finance |
| Field Report List | FR Reference Number, Date & Time, Physical Status |
| Hindrance Register List | Reference Number, Project ID & Name, Nature, Occurrence/Clearance dates, Days columns, Overlapping Period, Remarks |

---

## Out of Scope / TBD from PDF

- **FIT** tab — purpose not shown; add table when requirements are available.
- **Images Gallery** — may use union of `project_images`, `progress_images`, and `project_documents` with filters.
- **History / RESTORE WORK DETAILS** — consider `project_status_history` or soft-delete + audit log for workflow rollbacks.
- **Bill additions/deductions** line-item labels — PDF shows +/- sections without fixed field names; `description` + `amount` is sufficient initially.

---

*Source: `gpms-software.pdf` (12 pages, BMSICL GPMS UI screenshots). Generated for backend Django model design and migration planning.*
