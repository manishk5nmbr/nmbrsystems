"""Check HW vs HWC duplication, master-vs-district-report overlap, and district canonicalisation."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

DOCS = Path("docs")


def wb_path(filename: str) -> Path:
    matches = sorted(p for p in DOCS.rglob(filename) if not p.name.startswith("~$"))
    if not matches:
        raise FileNotFoundError(f"{filename} not found anywhere under {DOCS}/")
    return matches[0]


master = load_workbook(wb_path("Master Sheet-15-05-2026 (1).xlsx"), data_only=True)


def hdrs(ws, r=2):
    return [re.sub(r"\s+", " ", str(c).strip()) if c else "" for c in next(ws.iter_rows(min_row=r, max_row=r, values_only=True))]


print("### HWC vs HW header comparison")
h1, h2 = hdrs(master["HWC"]), hdrs(master["HW"])
for i, (a, b) in enumerate(zip(h1, h2), 1):
    if a or b:
        flag = "" if a == b else "   <-- DIFFERS"
        print(f"  {i:3d} HWC={a[:45]:45s} HW={b[:45]:45s}{flag}")

print("\n### HWC vs HW row-key comparison (district|block|location)")


def keys(ws, dist_c, block_c, loc_c):
    out = []
    for row in ws.iter_rows(min_row=3, values_only=True):
        if not isinstance(row[0], (int, float)):
            continue
        parts = []
        for c in (dist_c, block_c, loc_c):
            v = row[c - 1] if c and c <= len(row) else None
            parts.append(re.sub(r"\s+", " ", str(v).strip().lower()) if v else "")
        out.append("|".join(parts))
    return out


k_hwc = keys(master["HWC"], 2, 4, 5)
k_hw = keys(master["HW"], 2, 4, 5)
print(f"  HWC rows={len(k_hwc)}  HW rows={len(k_hw)}")
print(f"  identical sequence: {k_hwc == k_hw}")
s1, s2 = set(k_hwc), set(k_hw)
print(f"  distinct keys HWC={len(s1)} HW={len(s2)}  intersection={len(s1 & s2)}")
print(f"  only in HWC: {len(s1 - s2)}   only in HW: {len(s2 - s1)}")
dupes = [k for k, c in Counter(k_hwc).items() if c > 1]
print(f"  duplicate keys WITHIN HWC: {len(dupes)} (e.g. {dupes[:3]})")

print("\n### District canonicalisation proposal")
CANON = {
    "east chamaparan": "East Champaran", "east champaran": "East Champaran",
    "gaya ji": "Gaya Ji", "gaya": "Gaya Ji",
    "jahanabad": "Jehanabad", "jehanabad": "Jehanabad", "jehanabad.": "Jehanabad",
    "kaimur": "Kaimur", "kaimur (bhabua)": "Kaimur", "kamiur": "Kaimur",
    "purnea": "Purnea", "purnia": "Purnea",
    "muzaffarpur": "Muzaffarpur", "muzzafarpur": "Muzaffarpur",
    "saharsa": "Saharsa", "saharsha": "Saharsa",
    "bhojpur": "Bhojpur", "bhojpur.": "Bhojpur",
    "west champaran": "West Champaran",
}
raw = Counter()
for name in master.sheetnames:
    ws = master[name]
    h = [x.lower() for x in hdrs(ws)]
    dc = next((i + 1 for i, x in enumerate(h) if "district" in x), None)
    if not dc:
        continue
    for row in ws.iter_rows(min_row=3, values_only=True):
        if isinstance(row[0], (int, float)) and dc <= len(row) and row[dc - 1]:
            raw[str(row[dc - 1]).strip()] += 1
canon = Counter()
unresolved = []
for k, v in raw.items():
    low = k.strip().lower().rstrip(".")
    target = CANON.get(k.strip().lower()) or CANON.get(low) or k.strip().title()
    canon[target] += v
    if len(k.strip()) <= 3:
        unresolved.append((k, v))
print(f"  raw spellings: {len(raw)}  ->  canonical: {len(canon)}")
print(f"  suspicious/garbage values: {unresolved}")
print("  canonical list:")
for d, c in sorted(canon.items()):
    print(f"     {d:20s} {c:5d}")

print("\n### Master vs District-wise-report: is the district report a subset?")
dw = load_workbook(wb_path("District wise report-29.07.2026.xlsx"), data_only=True)
print(f"  district-report sheets: {len(dw.sheetnames)}  master districts: {len(canon)}")
dw_sheets = {s.strip().lower() for s in dw.sheetnames}
mc = {d.lower() for d in canon}
print(f"  in master but no district sheet: {sorted(mc - dw_sheets)}")
print(f"  district sheet but not in master: {sorted(dw_sheets - mc)}")
print("\n  district-report columns (Araria):")
for i, c in enumerate(hdrs(dw["Araria"]), 1):
    if c:
        print(f"    {i:3d} {c}")
