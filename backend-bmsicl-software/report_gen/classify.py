from __future__ import annotations

import re

from .seeds import FACILITY_TYPES

MAJOR_CLASSES = {
    "GMCH_GOI",
    "GMCH_GOB",
    "MODEL_HOSPITAL",
    "MCH",
    "SDH",
    "OTHER_MAJOR",
    "AYUSH_COLLEGE",
    "SADAR_HOSPITAL",
}

_OTHER_MAJOR_NEEDLES = (
    "swasth bhawan",
    "hostel",
    "mental hospital",
    "lnjpn",
    "dharmshala",
    "endocrin",
    "civil surgeon",
    "university of health",
    "igims",
    "pmch",
    "dental college",
    "lohia medical",
    "redevelopment of darbhanga",
)


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).lower()


def classify_facility(project_name: str, location: str = "") -> tuple[str, str]:
    """Return (facility_type_code, major_project_class)."""
    blob = _norm(f"{project_name} {location}")
    name = _norm(project_name)

    if "drug control" in name:
        return "DRUG_CONTROL_OFFICE", ""
    if "drug ware" in name:
        return "DRUG_WAREHOUSE", ""

    if "gmch (goi)" in name or "gmch(goi)" in name:
        return "GMCH_GOI", "GMCH_GOI"
    if re.search(r"\(\s*300\s*bedded|\(\s*500\s*bedded", name):
        return "GMCH_GOI", "GMCH_GOI"
    if "gmch (gob)" in name or "gmch(gob)" in name or "govt. medical college" in name:
        return "GMCH_GOB", "GMCH_GOB"
    if "model hospital" in name:
        return "MODEL_HOSPITAL", "MODEL_HOSPITAL"
    if re.search(r"\b(100|150)\s*bed(ed|ded)?\s+sadar", name) or "sadar hospital" in name and "bed" in name:
        return "SADAR_HOSPITAL", "SADAR_HOSPITAL"
    if "ayurved" in name or "homeopath" in name or "unani" in blob and "college" in name:
        if "college" in name:
            return "AYUSH_COLLEGE", "AYUSH_COLLEGE"
    if re.search(r"\bsd h\b", name) or name.startswith("sdh") or name == "sdh" or name.startswith("sdh,"):
        return "SDH", "SDH"
    if any(tok in name for tok in ("mch", "jlnmch", "skmch", "anmmch")) and "drug" not in name:
        return "MCH", "MCH"

    for code, _label, major, aliases in FACILITY_TYPES:
        for alias in aliases:
            if _norm(alias) and _norm(alias) in name:
                return code, major

    if any(n in blob for n in _OTHER_MAJOR_NEEDLES) and not name.startswith("hwc"):
        return "MISC", "OTHER_MAJOR"

    if name in {"hwc"} or name.startswith("hwc "):
        return "HWC", ""
    return "MISC", ""
