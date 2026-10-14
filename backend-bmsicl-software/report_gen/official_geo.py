from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DISTRICT_ALIASES = {
    "purnia": "purnea",
    "gaya": "gayaji",
    "dharbhanga": "darbhanga",
}

# Business-rule aliases that are not spelling variations:
# (district key, folded block name in data) -> official block name.
BLOCK_ALIASES = {
    ("araria", "sadar"): "Araria",
}

RESERVATION_MARK = re.compile(r"\s*\((sc|st)\)\s*", re.I)


def _fold(value: str) -> str:
    text = RESERVATION_MARK.sub(" ", value or "")
    return re.sub(r"[^a-z0-9]+", "", text.casefold())


def district_key(name: str) -> str:
    key = _fold(name)
    return DISTRICT_ALIASES.get(key, key)


def _csv_path(filename: str) -> Path | None:
    here = Path(__file__).resolve().parent
    candidates = [here / "data" / filename]
    for parent in here.parents:
        candidates.append(parent / "report-gen" / filename)
    for path in candidates:
        if path.is_file():
            return path
    return None


def _load_pairs(
    filename: str, district_col: str, name_col: str
) -> list[tuple[str, str]]:
    path = _csv_path(filename)
    if path is None:
        return []
    rows = []
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            district = " ".join((row.get(district_col) or "").split())
            name = " ".join((row.get(name_col) or "").split())
            if district and name:
                rows.append((district, name))
    return rows


@lru_cache(maxsize=1)
def official_constituencies() -> tuple[tuple[str, str], ...]:
    return tuple(_load_pairs("vidhan_sabha.csv", "district_name", "vidhan_sabha_name"))


@lru_cache(maxsize=1)
def official_blocks() -> tuple[tuple[str, str], ...]:
    return tuple(_load_pairs("block_names.csv", "district_name", "block_name"))


def official_geo_payload() -> dict:
    return {
        "district_aliases": {"Purnia": "Purnea", "Gaya": "Gaya Ji"},
        "block_aliases": [
            {"district_key": district, "name_key": name, "official": official}
            for (district, name), official in BLOCK_ALIASES.items()
        ],
        "constituencies": [
            {"district": district, "name": name}
            for district, name in official_constituencies()
        ],
        "blocks": [
            {"district": district, "name": name} for district, name in official_blocks()
        ],
    }


def _pairs_for(kind: str) -> tuple[tuple[str, str], ...]:
    if kind == "constituencies":
        return official_constituencies()
    if kind == "blocks":
        return official_blocks()
    return ()


@lru_cache(maxsize=2)
def _index(kind: str):
    by_district: dict[str, list[tuple[str, str]]] = {}
    by_name: dict[str, list[tuple[str, str]]] = {}
    for district, name in _pairs_for(kind):
        item = (district, name)
        by_district.setdefault(district_key(district), []).append(item)
        by_name.setdefault(_fold(name), []).append(item)
    return by_district, by_name


def _levenshtein(left: str, right: str) -> int:
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    previous = list(range(len(right) + 1))
    for i, lch in enumerate(left, start=1):
        current = [i]
        for j, rch in enumerate(right, start=1):
            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + (lch != rch),
                )
            )
        previous = current
    return previous[-1]


def _closest(name: str, options: list[tuple[str, str]]) -> tuple[str, str] | None:
    folded = _fold(name)
    if not folded:
        return None
    ranked = []
    for district, official in options:
        other = _fold(official)
        if not other:
            continue
        distance = _levenshtein(folded, other)
        longer = max(len(folded), len(other))
        if longer <= 2:
            continue
        limit = 1 if longer < 8 else 2
        if distance <= limit:
            ranked.append((distance, len(official), district, official))
    if not ranked:
        return None
    ranked.sort()
    _distance, _length, district, official = ranked[0]
    return district, official


@dataclass(frozen=True)
class GeoSuggestion:
    ok: bool
    issue: str | None
    stored: str
    stored_district: str
    suggested: str
    suggested_district: str
    note: str

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "issue": self.issue or "",
            "stored": self.stored,
            "stored_district": self.stored_district,
            "suggested": self.suggested,
            "suggested_district": self.suggested_district,
            "note": self.note,
        }


@lru_cache(maxsize=8192)
def suggest_place(kind: str, district: str, name: str) -> GeoSuggestion:
    stored = " ".join((name or "").split())
    stored_district = " ".join((district or "").split())
    if not stored:
        return GeoSuggestion(True, None, "", stored_district, "", stored_district, "")
    by_district, by_name = _index(kind)
    noun = "Vidhan Sabha" if kind == "constituencies" else "block"
    local = (
        by_district.get(district_key(stored_district), []) if stored_district else []
    )
    for official_district, official_name in local:
        if official_name.casefold() == stored.casefold():
            return GeoSuggestion(
                True,
                None,
                stored,
                stored_district,
                official_name,
                official_district,
                "",
            )
    for official_district, official_name in local:
        if _fold(official_name) == _fold(stored):
            return GeoSuggestion(
                False,
                "alias",
                stored,
                stored_district,
                official_name,
                official_district,
                f"In data: {stored}. Official list: {official_name}.",
            )
    if kind == "blocks":
        alias_target = BLOCK_ALIASES.get((district_key(stored_district), _fold(stored)))
        for official_district, official_name in local:
            if alias_target and official_name.casefold() == alias_target.casefold():
                return GeoSuggestion(
                    False,
                    "alias",
                    stored,
                    stored_district,
                    official_name,
                    official_district,
                    f"In data: {stored}. Official list: {official_name}.",
                )
    others = [
        item
        for item in by_name.get(_fold(stored), [])
        if district_key(item[0]) != district_key(stored_district)
    ]
    if others:
        labels = []
        seen = set()
        for official_district, official_name in others:
            key = district_key(official_district)
            if key in seen:
                continue
            seen.add(key)
            labels.append(official_district)
        preview = ", ".join(labels[:3])
        extra = f" (+{len(labels) - 3} more)" if len(labels) > 3 else ""
        suggested_district, suggested_name = others[0]
        return GeoSuggestion(
            False,
            "wrong_district",
            stored,
            stored_district,
            suggested_name,
            suggested_district,
            f"In data: {stored} under {stored_district or 'no district'}. "
            f"Official list places this {noun} in {preview}{extra}.",
        )
    close = _closest(stored, local) if local else None
    if close:
        official_district, official_name = close
        return GeoSuggestion(
            False,
            "alias",
            stored,
            stored_district,
            official_name,
            official_district,
            f"In data: {stored}. Official list for {official_district} has {official_name}.",
        )
    if stored_district and local:
        note = (
            f"In data: {stored} under {stored_district}. "
            f"Not in the official {noun} list for that district."
        )
    elif stored_district:
        note = f"In data: {stored} under {stored_district}. District is not in the official list."
    else:
        note = f"In data: {stored}. No district to check against the official list."
    return GeoSuggestion(
        False,
        "unknown",
        stored,
        stored_district,
        "",
        stored_district,
        note,
    )


def suggest_block(district: str, name: str) -> GeoSuggestion:
    return suggest_place("blocks", district, name)


def suggest_constituency(district: str, name: str) -> GeoSuggestion:
    return suggest_place("constituencies", district, name)
