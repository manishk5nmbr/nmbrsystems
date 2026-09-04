"""Dump the structure of every .xlsx in a folder so we can reverse-engineer the data model.

For each sheet we report dimensions, the detected header row, column headers,
a few sample data rows, per-column type/fill statistics and any formulas used.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

MAX_SCAN_ROWS = 400
MAX_SAMPLE_ROWS = 6
MAX_COLS = 80


def cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()[:10]
    text = str(value).strip()
    return re.sub(r"\s+", " ", text)


def score_header_row(row: list[str]) -> float:
    """Header rows are wide, mostly text, and rarely numeric."""
    filled = [c for c in row if c]
    if len(filled) < 2:
        return 0.0
    numeric = sum(1 for c in filled if re.fullmatch(r"[-+]?[\d.,%]+", c))
    wordy = sum(1 for c in filled if re.search(r"[A-Za-z]{3}", c))
    return len(filled) + 2 * wordy - 3 * numeric


def detect_header(grid: list[list[str]]) -> int:
    best_idx, best_score = 0, -1.0
    for idx, row in enumerate(grid[:25]):
        score = score_header_row(row)
        if score > best_score:
            best_idx, best_score = idx, score
    return best_idx


def guess_kind(values: list) -> str:
    kinds = Counter()
    for v in values:
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        if isinstance(v, bool):
            kinds["bool"] += 1
        elif isinstance(v, (dt.datetime, dt.date)):
            kinds["date"] += 1
        elif isinstance(v, (int, float)):
            kinds["number"] += 1
        elif isinstance(v, str) and v.startswith("="):
            kinds["formula"] += 1
        else:
            kinds["text"] += 1
    if not kinds:
        return "empty"
    return kinds.most_common(1)[0][0]


def profile_sheet(ws_values, ws_formulas) -> dict:
    grid: list[list[str]] = []
    raw: list[list] = []
    for row in ws_values.iter_rows(min_row=1, max_row=MAX_SCAN_ROWS, max_col=MAX_COLS, values_only=True):
        raw.append(list(row))
        grid.append([cell_text(c) for c in row])

    while grid and not any(grid[-1]):
        grid.pop()
        raw.pop()

    info: dict = {
        "max_row": ws_values.max_row,
        "max_col": ws_values.max_column,
        "state": ws_values.sheet_state,
        "merged_ranges": len(ws_values.merged_cells.ranges),
    }
    if not grid:
        info["empty"] = True
        return info

    header_idx = detect_header(grid)
    info["header_row"] = header_idx + 1
    info["preamble"] = [" | ".join(c for c in r if c) for r in grid[:header_idx] if any(r)][:4]

    headers = grid[header_idx]
    # Stitch two-row headers together when the row below also looks like labels.
    sub = grid[header_idx + 1] if header_idx + 1 < len(grid) else []
    if sub and score_header_row(sub) > 0.6 * score_header_row(headers):
        headers = [
            (f"{a} / {b}" if a and b and a != b else (a or b)) for a, b in zip(headers, sub + [""] * len(headers))
        ]
        data_start = header_idx + 2
    else:
        data_start = header_idx + 1

    body = raw[data_start:]
    columns = []
    for ci in range(min(len(headers), MAX_COLS)):
        col_vals = [r[ci] if ci < len(r) else None for r in body]
        non_empty = [v for v in col_vals if v is not None and str(v).strip() != ""]
        name = headers[ci] or f"(col {ci + 1})"
        if not non_empty and not headers[ci]:
            continue
        samples = []
        for v in non_empty[:3]:
            t = cell_text(v)
            samples.append(t[:60])
        columns.append(
            {
                "idx": ci + 1,
                "name": name[:120],
                "kind": guess_kind(col_vals),
                "filled": len(non_empty),
                "distinct": len({cell_text(v) for v in non_empty}),
                "samples": samples,
            }
        )
    info["columns"] = columns
    info["sample_rows"] = [
        [c[:40] for c in r] for r in grid[data_start : data_start + MAX_SAMPLE_ROWS] if any(r)
    ]

    if ws_formulas is not None:
        formulas = Counter()
        for row in ws_formulas.iter_rows(min_row=1, max_row=min(MAX_SCAN_ROWS, ws_formulas.max_row), max_col=MAX_COLS):
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    normalized = re.sub(r"\d+", "n", c.value)
                    formulas[normalized[:110]] += 1
        info["formula_count"] = sum(formulas.values())
        info["formulas"] = formulas.most_common(8)
        funcs = Counter()
        for f, n in formulas.items():
            for fn in re.findall(r"([A-Z][A-Z0-9.]{2,})\(", f):
                funcs[fn] += n
        info["functions"] = funcs.most_common(12)
    return info


def profile_file(path: Path) -> dict:
    out: dict = {"file": path.name, "path": str(path), "size_kb": round(path.stat().st_size / 1024)}
    wb_v = load_workbook(path, data_only=True, read_only=False)
    try:
        wb_f = load_workbook(path, data_only=False, read_only=False)
    except Exception:
        wb_f = None
    out["sheets"] = {}
    for name in wb_v.sheetnames:
        ws_f = wb_f[name] if wb_f is not None and name in wb_f.sheetnames else None
        try:
            out["sheets"][name] = profile_sheet(wb_v[name], ws_f)
        except Exception as exc:  # keep going, note the failure
            out["sheets"][name] = {"error": f"{type(exc).__name__}: {exc}"}
    wb_v.close()
    if wb_f is not None:
        wb_f.close()
    return out


def render(profile: dict) -> list[str]:
    L = [f"## {profile['file']}  ({profile['size_kb']} KB)", ""]
    L.append(f"Path: `{profile.get('path', profile['file'])}`")
    L.append("")
    L.append(f"Sheets ({len(profile['sheets'])}): " + ", ".join(f"`{s}`" for s in profile["sheets"]))
    L.append("")
    for name, s in profile["sheets"].items():
        L.append(f"### sheet: `{name}`")
        if s.get("error"):
            L.append(f"- ERROR: {s['error']}")
            L.append("")
            continue
        L.append(
            f"- dims: {s['max_row']} rows x {s['max_col']} cols | state: {s['state']} | merged: {s['merged_ranges']}"
        )
        if s.get("empty"):
            L.append("- EMPTY")
            L.append("")
            continue
        L.append(f"- header row: {s['header_row']}")
        for p in s.get("preamble", []):
            L.append(f"- title/preamble: {p[:200]}")
        if s.get("formula_count"):
            L.append(f"- formulas: {s['formula_count']} | functions: " + ", ".join(f"{f}({n})" for f, n in s["functions"]))
        L.append("")
        L.append("| # | column | kind | filled | distinct | samples |")
        L.append("|---|--------|------|--------|----------|---------|")
        for c in s.get("columns", []):
            samples = " ; ".join(c["samples"]).replace("|", "/")
            L.append(
                f"| {c['idx']} | {c['name'].replace('|', '/')} | {c['kind']} | {c['filled']} | {c['distinct']} | {samples} |"
            )
        L.append("")
        if s.get("formulas"):
            L.append("<details><summary>top formulas</summary>")
            L.append("")
            for f, n in s["formulas"]:
                L.append(f"- `{f}`  x{n}")
            L.append("")
            L.append("</details>")
            L.append("")
    return L


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path, default=Path("analysis/generated/_raw_inventory.md"))
    ap.add_argument("--json", type=Path, default=Path("analysis/generated/_raw_inventory.json"))
    args = ap.parse_args()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.json.parent.mkdir(parents=True, exist_ok=True)

    files = sorted(p for p in args.folder.rglob("*.xlsx") if not p.name.startswith("~$"))
    profiles = []
    lines = ["# Raw workbook inventory", "", f"Source folder: `{args.folder}` — {len(files)} workbooks", ""]
    for p in files:
        print(f"scanning {p.name} ...", flush=True)
        try:
            prof = profile_file(p)
        except Exception as exc:
            lines += [f"## {p.name}", "", f"FAILED TO OPEN: {type(exc).__name__}: {exc}", ""]
            continue
        profiles.append(prof)
        lines += render(prof)

    args.out.write_text("\n".join(lines), encoding="utf-8")
    args.json.write_text(json.dumps(profiles, indent=1, default=str), encoding="utf-8")
    print(f"\nwrote {args.out} and {args.json}")


if __name__ == "__main__":
    main()
