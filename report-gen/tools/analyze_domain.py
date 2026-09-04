"""Quantify the domain: record counts, controlled vocabularies, duplicate files, data quality."""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook

DOCS = Path("docs")


def workbooks() -> list[Path]:
    """Every source workbook, wherever it sits under docs/ (docs/ itself, docs/reports/, ...)."""
    return sorted(p for p in DOCS.rglob("*.xlsx") if not p.name.startswith("~$"))


def wb_path(filename: str) -> Path:
    """Resolve a workbook by filename regardless of which subfolder it lives in."""
    matches = [p for p in workbooks() if p.name == filename]
    if not matches:
        raise FileNotFoundError(f"{filename} not found anywhere under {DOCS}/")
    return matches[0]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def header_map(ws, header_row: int) -> dict[str, int]:
    out = {}
    for ci, c in enumerate(next(ws.iter_rows(min_row=header_row, max_row=header_row, values_only=True)), start=1):
        if c and str(c).strip():
            out[re.sub(r"\s+", " ", str(c).strip()).lower()] = ci
    return out


def find_col(hmap: dict[str, int], *needles: str) -> int | None:
    for k, v in hmap.items():
        if all(n in k for n in needles):
            return v
    return None


print("=" * 70)
print("DUPLICATE / NEAR-DUPLICATE FILES")
print("=" * 70)
files = workbooks()
by_hash = defaultdict(list)
for p in files:
    by_hash[sha(p)].append(p.name)
for h, names in by_hash.items():
    if len(names) > 1:
        print(f"  IDENTICAL {h}: {names}")
# same-stem pairs
stems = defaultdict(list)
for p in files:
    base = re.sub(r"\s*\(\d+\)", "", p.stem).strip().rstrip(".")
    stems[base].append(p.name)
for base, names in stems.items():
    if len(names) > 1 and len({sha(wb_path(n)) for n in names}) > 1:
        print(f"  SAME NAME, DIFFERENT CONTENT: {base} -> {names}")

print()
print("=" * 70)
print("MASTER SHEET: per-sheet record counts + vocabularies")
print("=" * 70)
master = wb_path("Master Sheet-15-05-2026 (1).xlsx")
wb = load_workbook(master, data_only=True)
districts, schemes, funds, agencies = Counter(), Counter(), Counter(), Counter()
total = 0
print(f"{'sheet':34s} {'rows':>6s} {'A/A unit':>10s}  columns")
for name in wb.sheetnames:
    ws = wb[name]
    hmap = header_map(ws, 2)
    c_sl = find_col(hmap, "sl") or 1
    c_dist = find_col(hmap, "district")
    c_proj = find_col(hmap, "name of project") or find_col(hmap, "project")
    c_fund = find_col(hmap, "source of fund")
    c_ag = find_col(hmap, "name of agency") or find_col(hmap, "agency")
    aa_key = next((k for k in hmap if k.startswith("a") and ("a amount" in k or "/a amount" in k)), "")
    unit = "Cr" if "cr" in aa_key else ("Lakh" if "lakh" in aa_key else "?")

    n = 0
    for row in ws.iter_rows(min_row=3, max_row=ws.max_row, values_only=True):
        sl = row[c_sl - 1] if c_sl <= len(row) else None
        if not isinstance(sl, (int, float)):
            continue
        n += 1
        if c_dist and c_dist <= len(row) and row[c_dist - 1]:
            districts[str(row[c_dist - 1]).strip()] += 1
        if c_proj and c_proj <= len(row) and row[c_proj - 1]:
            schemes[str(row[c_proj - 1]).strip()[:55]] += 1
        if c_fund and c_fund <= len(row) and row[c_fund - 1]:
            funds[str(row[c_fund - 1]).strip()] += 1
        if c_ag and c_ag <= len(row) and row[c_ag - 1]:
            agencies[str(row[c_ag - 1]).strip()[:45]] += 1
    total += n
    print(f"{name:34s} {n:6d} {unit:>10s}  {len(hmap)}")
print(f"{'TOTAL':34s} {total:6d}")

print()
print(f"-- distinct district spellings in master: {len(districts)}")
for d, c in sorted(districts.items()):
    print(f"     {d!r}: {c}")

print()
print(f"-- distinct 'Source of Fund' values: {len(funds)}")
for d, c in funds.most_common():
    print(f"     {d!r}: {c}")

print()
print(f"-- distinct 'Name of Project' values: {len(schemes)}")
for d, c in schemes.most_common(40):
    print(f"     {d!r}: {c}")

print()
print(f"-- distinct agencies (top 25 of {len(agencies)}):")
for d, c in agencies.most_common(25):
    print(f"     {d!r}: {c}")

print()
print("=" * 70)
print("DISTRICT-WISE REPORT: counts per district sheet")
print("=" * 70)
dw = wb_path("District wise report-29.07.2026.xlsx")
wb2 = load_workbook(dw, data_only=True)
tot2 = 0
for name in wb2.sheetnames:
    ws = wb2[name]
    n = sum(
        1
        for row in ws.iter_rows(min_row=3, max_row=ws.max_row, values_only=True)
        if isinstance(row[0], (int, float))
    )
    tot2 += n
    print(f"  {name:20s} {n:5d}")
print(f"  {'TOTAL':20s} {tot2:5d}")

print()
print("=" * 70)
print("STATUS VOCABULARY (free text 'Project Completed' / 'Physical Progress')")
print("=" * 70)
for fn, sheet, col_needles in [
    ("XV-FC-SHS Format.xlsx", "317-BPHU", ("physical progress",)),
    ("XV-FC-SHS Format.xlsx", "CHC XV 54", ("project completed",)),
    ("PM-ABHIM Projects-SHS Format.xlsx", "158 BPHU", ("project completed",)),
]:
    try:
        p = wb_path(fn)
    except FileNotFoundError:
        continue
    w = load_workbook(p, data_only=True)
    if sheet not in w.sheetnames:
        continue
    ws = w[sheet]
    hmap = header_map(ws, 2)
    ci = find_col(hmap, *col_needles)
    if not ci:
        continue
    vals = Counter(
        str(r[ci - 1]).strip()[:60]
        for r in ws.iter_rows(min_row=3, max_row=ws.max_row, values_only=True)
        if ci <= len(r) and r[ci - 1] not in (None, "")
    )
    print(f"\n  {fn} :: {sheet} :: col{ci} ({len(vals)} distinct)")
    for v, c in vals.most_common(20):
        print(f"     {v!r}: {c}")

print()
print("=" * 70)
print("PERCENT SCALE INCONSISTENCY CHECK (master sheet physical progress)")
print("=" * 70)
for name in wb.sheetnames:
    ws = wb[name]
    hmap = header_map(ws, 2)
    ci = find_col(hmap, "progress as on 15")
    if not ci:
        continue
    vals = [
        r[ci - 1]
        for r in ws.iter_rows(min_row=4, max_row=ws.max_row, values_only=True)
        if ci <= len(r) and isinstance(r[ci - 1], (int, float))
    ]
    if not vals:
        continue
    frac = sum(1 for v in vals if 0 < v <= 1)
    pct = sum(1 for v in vals if v > 1)
    print(f"  {name:34s} n={len(vals):4d}  0-1 scale: {frac:4d}   >1 (0-100) scale: {pct:4d}")
