"""Build an ER diagram from docs/Data Details.xlsx → ProposedDBStructure.

Run from backend-bmsicl-software/:

    python scripts/export_proposed_er.py

Writes into <repo>/docs/:
    proposed-db-er-diagram.mmd
    proposed-db-er-diagram.png
    proposed-db-er-diagram.svg
"""

from __future__ import annotations

import math
import re
from collections import OrderedDict
from pathlib import Path

from openpyxl import load_workbook
from PIL import Image, ImageDraw, ImageFont

BACKEND_ROOT = Path(__file__).resolve().parents[1]
DOCS = BACKEND_ROOT.parent / "docs"
SOURCE = DOCS / "Data Details.xlsx"
SHEET = "ProposedDBStructure"

GROUPS = {
    "ProjectMaster": "core",
    "AdministrativeRevision": "approvals",
    "TechnicalRevision": "approvals",
    "TenderDetails": "tender",
    "SupplementryDetails": "tender",
    "ProjectMilestones": "progress",
    "PhysicalProgress": "progress",
    "FinancialProgress": "progress",
    "ProjectBills": "finance",
    "ProjectBillPayment": "finance",
}

GROUP_COLOR = {
    "core": ((232, 236, 248), (91, 110, 168)),
    "approvals": ((236, 244, 232), (88, 132, 86)),
    "tender": ((255, 244, 220), (176, 132, 48)),
    "progress": ((232, 244, 248), (64, 128, 148)),
    "finance": ((248, 236, 232), (168, 96, 80)),
}

EDGE_COLOR = {
    "core": (91, 110, 168),
    "approvals": (88, 132, 86),
    "tender": (176, 132, 48),
    "progress": (64, 128, 148),
    "finance": (168, 96, 80),
}

LAYOUT = [
    ["ProjectMaster"],
    ["TenderDetails", "SupplementryDetails"],
    ["AdministrativeRevision", "TechnicalRevision", "ProjectMilestones"],
    ["PhysicalProgress", "FinancialProgress", "ProjectBills", "ProjectBillPayment"],
]

RELATIONS = [
    ("ProjectMaster", "AdministrativeRevision", "ProjectId"),
    ("ProjectMaster", "TenderDetails", "ProjectId"),
    ("ProjectMaster", "TechnicalRevision", "ProjectId"),
    ("ProjectMaster", "SupplementryDetails", "ProjectId"),
    ("ProjectMaster", "ProjectMilestones", "ProjectId"),
    ("ProjectMaster", "PhysicalProgress", "ProjectId"),
    ("ProjectMaster", "FinancialProgress", "ProjectId"),
    ("ProjectMaster", "ProjectBills", "ProjectId"),
    ("ProjectBills", "ProjectBillPayment", "RABillNumber"),
]

MARGIN = 36
TITLE_H = 110
BOX_W = 360
PAD_X = 48
PAD_Y = 28
HEADER_H = 48
ROW_H = 18
LEGEND_H = 56


def ident(name: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_]+", "_", (name or "").strip())
    return text.strip("_") or "col"


def infer_type(column: str) -> str:
    name = re.sub(r"[^a-z0-9]+", "", column.lower())
    if name in {"projectid"} or name.endswith("id") and "project" in name:
        return "int"
    if any(
        token in name
        for token in (
            "amount",
            "percent",
            "gst",
            "tds",
            "fee",
            "royality",
            "royalty",
            "centage",
            "penalty",
            "escalation",
            "allotted",
            "balance",
            "paid",
            "gross",
            "basic",
            "seigniorage",
        )
    ):
        return "decimal"
    if any(token in name for token in ("date", "createdat", "createdon", "updatedon", "till")):
        return "date"
    if any(token in name for token in ("attachment", "file", "photo")):
        return "file"
    return "varchar"


def is_fk(table: str, column: str) -> bool:
    key = re.sub(r"[^a-z0-9]+", "", column.lower())
    if table != "ProjectMaster" and key == "projectid":
        return True
    if table == "ProjectBillPayment" and key == "rabillnumber":
        return True
    return False


def is_pk(table: str, column: str) -> bool:
    key = re.sub(r"[^a-z0-9]+", "", column.lower())
    return table == "ProjectMaster" and key == "projectid"


def load_tables() -> OrderedDict[str, list[tuple[str, str]]]:
    wb = load_workbook(SOURCE, data_only=True)
    if SHEET not in wb.sheetnames:
        raise SystemExit(f"Sheet {SHEET!r} not found. Have: {wb.sheetnames}")
    ws = wb[SHEET]
    tables: OrderedDict[str, list[tuple[str, str]]] = OrderedDict()
    for row in ws.iter_rows(min_row=2, values_only=True):
        table = str(row[0] or "").strip()
        column = str(row[1] or "").strip()
        note = str(row[2] or "").strip() if len(row) > 2 else ""
        if not table or not column:
            continue
        tables.setdefault(table, []).append((column, note))
    return tables


def mermaid_block(table: str, columns: list[tuple[str, str]]) -> str:
    lines = [f"    {ident(table)} {{"]
    seen: set[str] = set()
    for column, _note in columns:
        name = ident(column)
        suffix = 2
        while name in seen:
            name = f"{ident(column)}_{suffix}"
            suffix += 1
        seen.add(name)
        mark = " PK" if is_pk(table, column) else (" FK" if is_fk(table, column) else "")
        lines.append(f"        {infer_type(column)} {name}{mark}")
    lines.append("    }")
    return "\n".join(lines)


def write_mermaid(tables: OrderedDict[str, list[tuple[str, str]]], dest: Path) -> None:
    lines = [
        "%% Proposed database structure ER diagram",
        "%% Source: docs/Data Details.xlsx → ProposedDBStructure",
        "%% Generated by backend-bmsicl-software/scripts/export_proposed_er.py",
        "erDiagram",
    ]
    for table, columns in tables.items():
        lines.append(mermaid_block(table, columns))
    for parent, child, label in RELATIONS:
        if parent in tables and child in tables:
            lines.append(f'    {ident(parent)} ||--o{{ {ident(child)} : "{label}"')
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_font(names, size):
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def layout(tables: OrderedDict[str, list[tuple[str, str]]]):
    geo = {}
    width = MARGIN + len(LAYOUT) * BOX_W + (len(LAYOUT) - 1) * PAD_X + MARGIN
    max_bottom = TITLE_H
    for ci, col in enumerate(LAYOUT):
        x = MARGIN + ci * (BOX_W + PAD_X)
        y = TITLE_H
        for table in col:
            cols = tables[table]
            h = HEADER_H + ROW_H * len(cols) + 10
            geo[table] = {"x": x, "y": y, "w": BOX_W, "h": h}
            y += h + PAD_Y
        max_bottom = max(max_bottom, y)
    height = max_bottom + LEGEND_H + MARGIN
    return geo, width, height


def bezier(p0, p1, p2, p3, steps=40):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        x = u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def route(geo, parent, child):
    pg, cg = geo[parent], geo[child]
    start = (pg["x"] + pg["w"], pg["y"] + pg["h"] / 2)
    end = (cg["x"], cg["y"] + 28)
    if cg["x"] >= pg["x"] + pg["w"]:
        dx = max(40.0, (end[0] - start[0]) * 0.4)
        return bezier(start, (start[0] + dx, start[1]), (end[0] - dx, end[1]), end), start, end
    start = (pg["x"] + pg["w"] / 2, pg["y"] + pg["h"])
    end = (cg["x"] + cg["w"] / 2, cg["y"])
    return bezier(start, start, end, end, steps=12), start, end


def draw_png(tables, geo, width, height, dest: Path, scale=2):
    S = scale
    img = Image.new("RGB", (width * S, height * S), (252, 252, 253))
    d = ImageDraw.Draw(img)
    f_title = load_font(["segoeuib.ttf", "arialbd.ttf"], 28 * S)
    f_sub = load_font(["segoeui.ttf", "arial.ttf"], 13 * S)
    f_box = load_font(["segoeuib.ttf", "arialbd.ttf"], 13 * S)
    f_col = load_font(["segoeui.ttf", "arial.ttf"], 11 * S)
    f_small = load_font(["segoeui.ttf", "arial.ttf"], 10 * S)
    f_card = load_font(["segoeuib.ttf", "arialbd.ttf"], 11 * S)

    def R(v):
        return int(v * S)

    d.text((R(MARGIN), R(32)), "Proposed database structure — ER diagram", font=f_title, fill=(24, 32, 46))
    d.text(
        (R(MARGIN), R(70)),
        f"{len(tables)} tables · {len(RELATIONS)} relationships · source: Data Details.xlsx / ProposedDBStructure",
        font=f_sub,
        fill=(104, 112, 128),
    )

    for parent, child, _label in RELATIONS:
        pts, start, end = route(geo, parent, child)
        colour = EDGE_COLOR[GROUPS[parent]]
        scaled = [(R(x), R(y)) for x, y in pts]
        d.line(scaled, fill=colour, width=max(1, int(1.6 * S)), joint="curve")
        (x1, y1), (x0, y0) = scaled[-1], scaled[-4]
        ang = math.atan2(y1 - y0, x1 - x0)
        size = 8 * S
        d.polygon(
            [
                (x1, y1),
                (x1 - size * math.cos(ang - 0.42), y1 - size * math.sin(ang - 0.42)),
                (x1 - size * math.cos(ang + 0.42), y1 - size * math.sin(ang + 0.42)),
            ],
            fill=colour,
        )
        d.text((R(start[0]) + 4 * S, R(start[1]) - 16 * S), "1", font=f_card, fill=colour)
        d.text((R(end[0]) - 16 * S, R(end[1]) - 16 * S), "N", font=f_card, fill=colour)

    for table, g in geo.items():
        fill, stroke = GROUP_COLOR[GROUPS[table]]
        x, y, w, h = R(g["x"]), R(g["y"]), R(g["w"]), R(g["h"])
        d.rounded_rectangle([x, y, x + w, y + h], radius=10 * S, fill=(255, 255, 255), outline=stroke, width=max(1, int(1.6 * S)))
        d.rounded_rectangle([x, y, x + w, y + R(HEADER_H)], radius=10 * S, fill=fill, outline=None)
        d.rectangle([x, y + R(HEADER_H) - 10 * S, x + w, y + R(HEADER_H)], fill=fill)
        d.line([x, y + R(HEADER_H), x + w, y + R(HEADER_H)], fill=stroke, width=max(1, int(1.6 * S)))
        d.text((x + 12 * S, y + 16 * S), table, font=f_box, fill=(24, 32, 46))
        cy = y + R(HEADER_H) + 4 * S
        for column, note in tables[table]:
            marker = "PK" if is_pk(table, column) else ("FK" if is_fk(table, column) else "")
            mcol = (58, 122, 84) if marker == "PK" else ((91, 133, 184) if marker == "FK" else (150, 155, 165))
            if marker:
                d.text((x + 12 * S, cy), marker, font=f_small, fill=mcol)
            label = column if len(column) <= 36 else column[:34] + "…"
            extra = f"  ({note})" if note else ""
            d.text((x + 38 * S, cy), label + extra, font=f_col, fill=(40, 48, 62))
            typ = infer_type(column)
            tw = d.textlength(typ, font=f_small)
            d.text((x + w - 12 * S - tw, cy), typ, font=f_small, fill=(150, 155, 165))
            cy += R(ROW_H)

    ly = height - MARGIN - LEGEND_H + 12
    d.text((R(MARGIN), R(ly)), "Groups", font=f_card, fill=(96, 104, 120))
    lx = MARGIN + 62
    for key, label in [
        ("core", "Project"),
        ("approvals", "Approvals"),
        ("tender", "Tender"),
        ("progress", "Progress"),
        ("finance", "Bills"),
    ]:
        fill, stroke = GROUP_COLOR[key]
        d.rounded_rectangle([R(lx), R(ly) - 1 * S, R(lx) + 13 * S, R(ly) + 12 * S], radius=3 * S, fill=fill, outline=stroke)
        d.text((R(lx) + 19 * S, R(ly)), label, font=f_small, fill=(96, 104, 120))
        lx += 24 + int(d.textlength(label, font=f_small) / S) + 22
    d.text(
        (R(MARGIN), R(ly + 24)),
        "Arrows: parent (1) → child (N). ProjectId links every child to ProjectMaster. "
        "ProjectBillPayment also links to ProjectBills by RABillNumber.",
        font=f_small,
        fill=(140, 146, 158),
    )
    img = img.resize((width, height), Image.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, "PNG")


def draw_svg(tables, geo, width, height, dest: Path):
    def rgb(t):
        return "rgb(%d,%d,%d)" % t

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" fill="#fcfcfd"/>',
        f'<text x="{MARGIN}" y="54" font-size="28" font-weight="700" fill="#18202e" '
        f'font-family="Segoe UI, system-ui, sans-serif">Proposed database structure — ER diagram</text>',
        f'<text x="{MARGIN}" y="80" font-size="13" fill="#687080" font-family="Segoe UI, system-ui, sans-serif">'
        f"{len(tables)} tables · {len(RELATIONS)} relationships · source: Data Details.xlsx / ProposedDBStructure</text>",
    ]
    for parent, child, _label in RELATIONS:
        pts, start, end = route(geo, parent, child)
        colour = EDGE_COLOR[GROUPS[parent]]
        path = "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        out.append(f'<path d="{path}" fill="none" stroke="{rgb(colour)}" stroke-width="1.6"/>')
        (x1, y1), (x0, y0) = pts[-1], pts[-4]
        ang = math.atan2(y1 - y0, x1 - x0)
        tri = " ".join(
            f"{px:.1f},{py:.1f}"
            for px, py in [
                (x1, y1),
                (x1 - 8 * math.cos(ang - 0.42), y1 - 8 * math.sin(ang - 0.42)),
                (x1 - 8 * math.cos(ang + 0.42), y1 - 8 * math.sin(ang + 0.42)),
            ]
        )
        out.append(f'<polygon points="{tri}" fill="{rgb(colour)}"/>')
        out.append(f'<text x="{start[0] + 4:.1f}" y="{start[1] - 6:.1f}" font-size="11" font-weight="700" fill="{rgb(colour)}">1</text>')
        out.append(f'<text x="{end[0] - 14:.1f}" y="{end[1] - 6:.1f}" font-size="11" font-weight="700" fill="{rgb(colour)}">N</text>')

    for table, g in geo.items():
        fill, stroke = GROUP_COLOR[GROUPS[table]]
        x, y, w, h = g["x"], g["y"], g["w"], g["h"]
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="#fff" stroke="{rgb(stroke)}" stroke-width="1.6"/>')
        out.append(
            f'<path d="M {x} {y + 10} a 10 10 0 0 1 10 -10 h {w - 20} a 10 10 0 0 1 10 10 '
            f'v {HEADER_H - 10} h -{w} Z" fill="{rgb(fill)}"/>'
        )
        out.append(f'<line x1="{x}" y1="{y + HEADER_H}" x2="{x + w}" y2="{y + HEADER_H}" stroke="{rgb(stroke)}" stroke-width="1.6"/>')
        out.append(f'<text x="{x + 12}" y="{y + 30}" font-size="13" font-weight="700" fill="#18202e">{table}</text>')
        cy = y + HEADER_H + 14
        for column, note in tables[table]:
            marker = "PK" if is_pk(table, column) else ("FK" if is_fk(table, column) else "")
            mcol = "rgb(58,122,84)" if marker == "PK" else ("rgb(91,133,184)" if marker == "FK" else "#969ba5")
            if marker:
                out.append(f'<text x="{x + 12}" y="{cy}" font-size="10" fill="{mcol}">{marker}</text>')
            label = column if len(column) <= 36 else column[:34] + "…"
            extra = f" ({note})" if note else ""
            out.append(f'<text x="{x + 38}" y="{cy}" font-size="11" fill="#28303e">{label}{extra}</text>')
            out.append(f'<text x="{x + w - 12}" y="{cy}" font-size="10" text-anchor="end" fill="#969ba5">{infer_type(column)}</text>')
            cy += ROW_H
    out.append("</svg>")
    dest.write_text("\n".join(out), encoding="utf-8")


def main():
    tables = load_tables()
    geo, width, height = layout(tables)
    write_mermaid(tables, DOCS / "proposed-db-er-diagram.mmd")
    draw_png(tables, geo, width, height, DOCS / "proposed-db-er-diagram.png")
    draw_svg(tables, geo, width, height, DOCS / "proposed-db-er-diagram.svg")
    print(f"Wrote {len(tables)} tables to")
    print(f"  {DOCS / 'proposed-db-er-diagram.mmd'}")
    print(f"  {DOCS / 'proposed-db-er-diagram.png'}")
    print(f"  {DOCS / 'proposed-db-er-diagram.svg'}")


if __name__ == "__main__":
    main()
