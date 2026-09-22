from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

from django.db import transaction

from .models import Contract, FacilityType, Project, ProjectStatus, Scheme
from .parser import parse_number

SKIP_COLUMNS = {"loa_issued_file", "loa_issued_file_url", "sl_no"}
NO_MERGE = {"region"}
EXTRA_COLUMNS = [
    ("region", "North / South"),
    ("scheme", "Scheme code"),
    ("status_label", "Status"),
    ("facility_type", "Facility type"),
    ("major_project_class", "Major project class"),
]
PROJECT_TEXT = {
    "location": ("location_text", 500),
    "gps_location": ("gps_location", 255),
    "latitude": ("latitude", 40),
    "longitude": ("longitude", 40),
    "project_group_name": ("project_group_name", 255),
    "project_name": ("project_name", 500),
    "description": ("description", None),
    "project_letter_num": ("project_letter_num", 80),
    "aa_amount": ("aa_amount_raw", None),
    "aa_amount_comments": ("aa_amount_comments", None),
    "revised_aa_amount": ("revised_aa_amount_raw", None),
    "revised_aa_comments": ("revised_aa_comments", None),
    "nit_publish_date": ("nit_publish_date_raw", 255),
    "nit_publish_comment": ("nit_publish_comment", None),
    "tec_completed": ("tec_completed_raw", 255),
    "tec_completed_comment": ("tec_completed_comment", None),
    "financial_complete": ("financial_complete_raw", 255),
    "financial_complete_comment": ("financial_complete_comment", None),
    "loa_issued": ("loa_issued_raw", 255),
    "loa_issued_note": ("loa_issued_note", 255),
    "duration_tentative": ("duration_tentative_raw", 80),
    "duration_actual": ("duration_actual_raw", 80),
    "expected_completion": ("expected_completion_raw", 255),
    "major_project_class": ("major_project_class", 32),
}
CONTRACT_TEXT = {
    "agency_notes": "agency_notes",
    "agreement_amount": "agreement_amount_raw",
    "agreement_amount_comments": "agreement_amount_comments",
    "revised_amount": "revised_amount_raw",
    "agreement_date": "agreement_date_raw",
    "work_order_date": "work_order_date_raw",
    "start_date": "start_date_raw",
    "completion_date": "scheduled_completion_raw",
}
PROGRESS_FIELDS = {"physical_pct", "financial_pct", "current_status", "remarks"}
MASTER_HINT = {
    "district",
    "constituency",
    "subdivision",
    "block",
    "panchayat",
    "fund",
    "agency",
    "facility_type",
}


def cleanup_columns():
    from .views import PROJECT_EXPORT_COLUMNS

    seen = set()
    columns = []
    for key, label in [*PROJECT_EXPORT_COLUMNS, *EXTRA_COLUMNS]:
        if key in SKIP_COLUMNS or key in seen:
            continue
        seen.add(key)
        columns.append(
            {
                "key": key,
                "label": label,
                "can_merge": key not in NO_MERGE,
                "master": key in MASTER_HINT,
            }
        )
    return columns


def _lookup():
    return {col["key"]: col for col in cleanup_columns()}


def _norm(value):
    if value is None:
        return ""
    return str(value).strip()


def _column_value(project, key):
    from .views import _fmt_pct, _fund_label, _iso_date, _status_label

    district = project.district
    if key == "district":
        return district.name_en if district else ""
    if key == "constituency":
        return project.constituency.name_en if project.constituency else ""
    if key == "subdivision":
        return project.subdivision.name_en if project.subdivision else ""
    if key == "block":
        return project.block.name_en if project.block else ""
    if key == "panchayat":
        return project.panchayat.name_en if project.panchayat else ""
    if key == "location":
        return _norm(project.location_text)
    if key == "gps_location":
        return _norm(project.gps_location)
    if key == "latitude":
        return _norm(project.latitude)
    if key == "longitude":
        return _norm(project.longitude)
    if key == "fund":
        return _fund_label(project)
    if key == "region":
        return _norm(district.region if district else "")
    if key == "scheme":
        return project.scheme.code if project.scheme else ""
    if key == "agency":
        return _norm(getattr(project, "agency_name", None))
    if key == "agency_notes":
        return _norm(getattr(project, "agency_notes", None))
    if key == "physical_pct":
        return _fmt_pct(getattr(project, "latest_physical", None))
    if key == "financial_pct":
        return _fmt_pct(getattr(project, "latest_financial", None))
    if key == "current_status":
        return _norm(getattr(project, "latest_status_text", None))
    if key == "remarks":
        return _norm(getattr(project, "latest_remarks", None))
    if key == "status_label":
        return _status_label(project.status)
    if key == "facility_type":
        return project.facility_type.name_en if project.facility_type else ""
    if key == "major_project_class":
        return _norm(project.major_project_class)
    if key == "aa_amount_revision_date":
        return _iso_date(project.aa_amount_revision_date)
    if key == "agreement_amount":
        return _norm(getattr(project, "agreement_raw", None))
    if key == "agreement_amount_comments":
        return _norm(getattr(project, "agreement_amount_comments", None))
    if key == "revised_amount":
        return _norm(getattr(project, "revised_raw", None))
    if key == "agreement_date":
        return _norm(getattr(project, "agreement_date_raw", None))
    if key == "work_order_date":
        return _norm(getattr(project, "work_order_date_raw", None))
    if key == "start_date":
        return _norm(getattr(project, "start_raw", None))
    if key == "completion_date":
        return _norm(getattr(project, "completion_raw", None))
    if key in PROJECT_TEXT:
        field, _limit = PROJECT_TEXT[key]
        raw = getattr(project, field, None)
        if key == "project_letter_num" and raw is None:
            return ""
        return _norm(raw)
    return ""


def _annotated_projects():
    from .views import _annotate_latest

    return _annotate_latest(
        Project.objects.select_related(
            "district",
            "subdivision",
            "block",
            "panchayat",
            "scheme",
            "facility_type",
            "constituency",
        )
    )


_WS = re.compile(r"\s+")
_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)
_PAIRWISE_CAP = 800


def _fold(value):
    return _WS.sub(" ", (value or "").casefold().strip())


def _compact(value):
    return _NON_WORD.sub("", (value or "").casefold())


def _levenshtein(left, right):
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    if len(left) > len(right):
        left, right = right, left
    prev = list(range(len(left) + 1))
    for i, rb in enumerate(right, 1):
        curr = [i]
        for j, lb in enumerate(left, 1):
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + (lb != rb)))
        prev = curr
    return prev[-1]


def _similar(left, right):
    if left == right or _fold(left) == _fold(right):
        return True
    compact_left, compact_right = _compact(left), _compact(right)
    if compact_left and compact_left == compact_right:
        return True
    short, long = sorted((compact_left, compact_right), key=len)
    if len(short) < 4 or (len(short) / len(long)) < 0.72:
        return False
    limit = 1 if len(short) < 8 else 2
    if _levenshtein(compact_left, compact_right) <= limit:
        return True
    return SequenceMatcher(None, compact_left, compact_right).ratio() >= 0.88


def _alias_map(values):
    nonempty = [value for value in values if value]
    aliases = {}
    if len(nonempty) < 2:
        return aliases
    parent = {value: value for value in nonempty}

    def find(value):
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    def union(left, right):
        root_left, root_right = find(left), find(right)
        if root_left != root_right:
            parent[root_right] = root_left

    by_fold = {}
    by_compact = {}
    for value in nonempty:
        by_fold.setdefault(_fold(value), []).append(value)
        compact = _compact(value)
        if len(compact) >= 4:
            by_compact.setdefault(compact, []).append(value)
    for group in (*by_fold.values(), *by_compact.values()):
        first = group[0]
        for other in group[1:]:
            union(first, other)
    if len(nonempty) <= _PAIRWISE_CAP:
        blocks = {}
        for value in nonempty:
            compact = _compact(value)
            blocks.setdefault(compact[:2] if len(compact) >= 2 else compact, []).append(
                value
            )
        for block in blocks.values():
            if len(block) > 250:
                continue
            for i, left in enumerate(block):
                for right in block[i + 1 :]:
                    if find(left) != find(right) and _similar(left, right):
                        union(left, right)
    groups = {}
    for value in nonempty:
        groups.setdefault(find(value), []).append(value)
    for members in groups.values():
        if len(members) < 2:
            continue
        ordered = sorted(members, key=str.casefold)
        for value in ordered:
            aliases[value] = [item for item in ordered if item != value]
    return aliases


def column_profile(column_key):
    spec = _lookup().get(column_key)
    if not spec:
        raise ValueError("Unknown column")
    counts = Counter()
    total = 0
    for project in _annotated_projects().iterator(chunk_size=400):
        counts[_column_value(project, column_key)] += 1
        total += 1
    blanks = counts.get("", 0)
    filled = total - blanks
    unique = len(counts)
    aliases = _alias_map(list(counts))
    alias_values = len(aliases)
    alias_groups = len(
        {tuple(sorted([value, *others])) for value, others in aliases.items()}
    )
    values = []
    ordered = sorted(
        counts.items(), key=lambda item: (item[0] != "", -item[1], item[0].casefold())
    )
    for value, count in ordered:
        siblings = aliases.get(value) or []
        values.append(
            {
                "value": value,
                "label": "(Blank)" if value == "" else value,
                "count": count,
                "pct": round((count / total) * 100, 1) if total else 0,
                "alias": bool(siblings),
                "aliases": siblings,
                "blank": value == "",
            }
        )
    return {
        "column": spec,
        "total": total,
        "filled": filled,
        "blanks": blanks,
        "unique": unique,
        "alias_groups": alias_groups,
        "alias_values": alias_values,
        "values": values,
    }


def _matching_ids(column_key, from_value):
    target = _norm(from_value)
    ids = []
    for project in _annotated_projects().iterator(chunk_size=400):
        if _column_value(project, column_key) == target:
            ids.append(project.id)
    return ids


def _status_code(label):
    from .views import _status_label

    text = _norm(label)
    if not text:
        return ""
    for code in ProjectStatus.values:
        if _status_label(code).lower() == text.lower() or code.lower() == text.lower():
            return code
    raise ValueError("Unknown status. Use a value from the column list.")


def _clip(value, limit):
    text = value or ""
    return text[:limit] if limit else text


def merge_column(column_key, from_value, to_value, user=None):
    from .activity import record_activity
    from .models import ActivitySource
    from .services import (CR_TO_RUPEES, get_or_create_block,
                           get_or_create_constituency, get_or_create_district,
                           get_or_create_panchayat, get_or_create_scheme,
                           get_or_create_subdivision, resolve_agency,
                           retain_geo_names)
    from .views import FUND_LABELS
    from .views import parse_number as parse_amt

    spec = _lookup().get(column_key)
    if not spec:
        raise ValueError("Unknown column")
    if not spec.get("can_merge"):
        raise ValueError("This column cannot be merged here.")
    source = _norm(from_value)
    target = _norm(to_value)
    if source == target:
        raise ValueError("Choose two different values to merge.")
    ids = _matching_ids(column_key, source)
    if not ids:
        raise ValueError("No projects currently have that value.")

    with transaction.atomic():
        qs = Project.objects.filter(id__in=ids)
        if column_key == "district":
            district = get_or_create_district(target, target) if target else None
            for project in qs.select_related(
                "constituency", "subdivision", "block", "panchayat"
            ):
                project.district = district
                retain_geo_names(project, district)
                project.save(
                    update_fields=[
                        "district",
                        "constituency",
                        "subdivision",
                        "block",
                        "panchayat",
                        "updated_date",
                    ]
                )
        elif column_key == "constituency":
            for project in qs.select_related("district"):
                if not target:
                    project.constituency = None
                elif not project.district:
                    raise ValueError("Set the district first on those projects.")
                else:
                    project.constituency = get_or_create_constituency(
                        project.district, target[:255]
                    )
                project.save(update_fields=["constituency", "updated_date"])
        elif column_key == "subdivision":
            for project in qs.select_related("district"):
                if not target:
                    project.subdivision = None
                elif not project.district:
                    raise ValueError("Set the district first on those projects.")
                else:
                    project.subdivision = get_or_create_subdivision(
                        project.district, target[:255]
                    )
                project.save(update_fields=["subdivision", "updated_date"])
        elif column_key == "block":
            for project in qs.select_related("district"):
                if not target:
                    project.block = None
                elif not project.district:
                    raise ValueError("Set the district first on those projects.")
                else:
                    project.block = get_or_create_block(project.district, target[:255])
                project.save(update_fields=["block", "updated_date"])
        elif column_key == "panchayat":
            for project in qs.select_related("district"):
                if not target:
                    project.panchayat = None
                elif not project.district:
                    raise ValueError("Set the district first on those projects.")
                else:
                    project.panchayat = get_or_create_panchayat(
                        project.district, target[:255]
                    )
                project.save(update_fields=["panchayat", "updated_date"])
        elif column_key == "fund":
            scheme = get_or_create_scheme(target) if target else None
            if target and scheme is None:
                for code, label in FUND_LABELS.items():
                    if label.lower() == target.lower():
                        scheme = get_or_create_scheme(code)
                        break
            qs.update(scheme=scheme)
        elif column_key == "scheme":
            scheme = get_or_create_scheme(target) if target else None
            qs.update(scheme=scheme)
        elif column_key == "agency":
            agency = resolve_agency(target) if target else None
            Contract.objects.filter(project_id__in=ids, is_active=True).update(
                agency=agency
            )
            has_contract = set(
                Contract.objects.filter(project_id__in=ids, is_active=True).values_list(
                    "project_id", flat=True
                )
            )
            missing = set(ids) - has_contract
            if missing and agency is not None:
                Contract.objects.bulk_create(
                    [Contract(project_id=pid, agency=agency) for pid in missing]
                )
        elif column_key == "facility_type":
            facility = (
                FacilityType.objects.filter(name_en__iexact=target).first()
                if target
                else None
            )
            if target and facility is None:
                facility = FacilityType.objects.filter(code__iexact=target).first()
            if target and facility is None:
                code = re.sub(r"[^A-Za-z0-9]+", "-", target).strip("-").upper()[:40]
                facility, _created = FacilityType.objects.get_or_create(
                    code=code or "UNKNOWN",
                    defaults={"name_en": target[:120]},
                )
            qs.update(facility_type=facility)
        elif column_key == "status_label":
            qs.update(status=_status_code(target))
        elif column_key == "aa_amount_revision_date":
            from .views import _parse_date

            parsed = _parse_date(target) if target else None
            qs.update(aa_amount_revision_date=parsed)
        elif column_key == "project_letter_num":
            if target and len(ids) > 1:
                raise ValueError(
                    "Project Letter No. must stay unique. Merge one project at a time."
                )
            if (
                target
                and Project.objects.exclude(id__in=ids)
                .filter(project_letter_num__iexact=target)
                .exists()
            ):
                raise ValueError("Project Letter No. is already used")
            qs.update(project_letter_num=target[:80] or None)
        elif column_key == "project_name":
            if not target:
                raise ValueError("Name of Project is required")
            qs.update(project_name=target[:500])
        elif column_key in PROJECT_TEXT:
            field, limit = PROJECT_TEXT[column_key]
            qs.update(**{field: _clip(target, limit)})
            if column_key == "aa_amount":
                amount, _raw = parse_amt(target)
                qs.update(
                    aa_amount_rupees=(
                        (amount * CR_TO_RUPEES) if amount is not None else None
                    )
                )
            if column_key == "revised_aa_amount":
                amount, _raw = parse_amt(target)
                qs.update(
                    revised_aa_amount_rupees=(
                        (amount * CR_TO_RUPEES) if amount is not None else None
                    )
                )
        elif column_key in CONTRACT_TEXT:
            field = CONTRACT_TEXT[column_key]
            Contract.objects.filter(project_id__in=ids, is_active=True).update(
                **{field: target}
            )
            if column_key == "revised_amount":
                amount, _raw = parse_amt(target)
                Contract.objects.filter(project_id__in=ids, is_active=True).update(
                    revised_amount_rupees=(
                        (amount * CR_TO_RUPEES) if amount is not None else None
                    )
                )
        elif column_key in PROGRESS_FIELDS:
            for project in qs:
                from .views import _active_progression, _active_snapshot

                snap = _active_snapshot(project)
                prog = _active_progression(project)
                if column_key in {"physical_pct", "financial_pct"}:
                    from .parser import parse_pct

                    amount, _scale = parse_pct(target)
                    if column_key == "physical_pct":
                        snap.physical_pct = amount
                        prog.physical_pct = amount
                    else:
                        snap.financial_pct = amount
                        prog.financial_pct = amount
                elif column_key == "current_status":
                    snap.current_status_text = target
                    prog.status_text = target
                else:
                    snap.remarks_text = target
                    prog.comments = target
                snap.save()
                prog.save()
        else:
            raise ValueError("This column cannot be merged here.")
        record_activity(
            actor=user,
            source=ActivitySource.CELL,
            entity_type="register",
            entity_id=1,
            entity_label="Project metadata",
            field=column_key,
            old_value=source or "(Blank)",
            new_value=target or "(Blank)",
            meta={"action": "merge", "count": len(ids), "column": spec["label"]},
        )
    return {"updated": len(ids), "column": spec, "from": source, "to": target}


def merge_message(result):
    label = result["column"]["label"]
    source = result["from"] or "(Blank)"
    target = result["to"] or "(Blank)"
    n = result["updated"]
    return (
        f"Merged {n} project{'s' if n != 1 else ''}: {label} “{source}” → “{target}”."
    )
