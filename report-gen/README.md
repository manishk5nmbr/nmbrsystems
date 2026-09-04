# BMSICL progress-report source data

Excel source of record, analysis notes, and inspection scripts for the
`report_gen` Django app and `/reports/` UI in this repo.

## Layout

```
docs/            Master Sheet, Conventional HWC, District-wise register
    reports/       official extracts R1–R5 plus other derived workbooks
    reports/archives/
analysis/        inventory, data model, catalogue, plan
  generated/     mechanical dumps (safe to regenerate)
tools/           inspection scripts that produce analysis/generated/
```

App code: Django `report_gen` (`api/app/report-gen/`), Angular `http://localhost:4200/reports/`.

## Import the district-wise master

From `backend-bmsicl-software/`:

```bash
python manage.py seed_report_gen
python manage.py import_district_wise --as-on 2026-07-29 --apply
```

The command defaults to `docs/District wise report-29.07.2026.xlsx` in this folder.

## Reproducing the analysis

Run from this folder (`report-gen/`):

```bash
uv pip install --python ../backend-bmsicl-software/venv_3.13/bin/python -r requirements.txt

python tools/inspect_workbooks.py docs   # -> analysis/generated/_raw_inventory.{md,json}
python tools/analyze_domain.py > analysis/generated/_analysis.txt
python tools/check_overlaps.py
```
