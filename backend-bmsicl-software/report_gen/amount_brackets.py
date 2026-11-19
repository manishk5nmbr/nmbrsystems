"""Amount Bracket Dashboard: how many projects, and how much money, fall in each
cost range, split by status.

Every number is read from the master grid queryset (``master_base_qs``) with the
user's district scope applied, so it matches the Projects register and the Scheme
Wise Dashboard. A bar opens the register through ``amount_band`` (see
``apply_amount_filters``), which uses the same amount and the same edges.
"""

from bisect import bisect_right
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.db.models import Count
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from authentication.access import apply_district_scope, apply_project_scope
from core_app.view_helpers import parse_bool

from .master_grid import CR_TO_RUPEES, _latest, master_base_qs
from .models import District, ProjectStatus, Scheme
from .schema_models import AdministrativeApproval, ProjectAgreement
from .scheme_dashboard import _parse_id, _scheme_label, status_bucket
from .software_settings import MAX_AMOUNT_BRACKET_EDGE_CR, amount_bracket_edges


@dataclass(frozen=True)
class AmountBasis:
    label: str
    model: type
    field: str
    order: tuple[str, ...]

    def expression(self):
        """The project's latest amount (rupees), the same value the register shows."""
        return _latest(self.model, self.field, *self.order)


#: Which amount a project is bracketed on. The order is the order of the toggle.
BASES = {
    "aa": AmountBasis(
        "A.A. amount", AdministrativeApproval, "amount", ("-approval_date", "-id")
    ),
    "agreement": AmountBasis(
        "Agreement amount",
        ProjectAgreement,
        "agreement_amount",
        ("-agreement_date", "-id"),
    ),
}
DEFAULT_BASIS = "aa"

#: Status keys from the Scheme Wise Dashboard, in work order: done, running, on
#: the way, not started, stuck. Dropped is last because it is hidden by default.
STATUS_ORDER = (
    ("completed", "Completed"),
    ("in_progress", "In-Progress"),
    ("loa", "LoA/Agreement"),
    ("tender", "In-Tender"),
    ("not_started", "Work Not Started"),
    ("land_issue", "Land Issue"),
    ("others", "Others"),
    ("dropped", "Dropped"),
)
STATUS_KEYS = tuple(key for key, _label in STATUS_ORDER)

MISSING_KEY = "missing"
MISSING_LABEL = "Amount not entered"
#: "Large project" line on the summary card, in crore.
LARGE_PROJECT_CR = Decimal("100")


def _cr_text(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _to_cr(rupees: Decimal) -> float:
    return float(round(rupees / CR_TO_RUPEES, 2))


def _pct(part, whole) -> float:
    return float(round(Decimal(part) * 100 / Decimal(whole), 1)) if whole else 0.0


def bracket_defs(edges: list[Decimal]) -> list[dict]:
    """One bracket per gap between edges, plus one below the first and one from the last.

    Each bracket includes its lower edge: with edges 5 and 10, exactly 10 Cr is in "10 – …".
    """
    bounds = [None, *edges, None]
    brackets = []
    for index in range(len(bounds) - 1):
        low, high = bounds[index], bounds[index + 1]
        if low is None:
            label = f"< {_cr_text(high)}"
        elif high is None:
            label = f"≥ {_cr_text(low)}"
        else:
            label = f"{_cr_text(low)} – {_cr_text(high)}"
        brackets.append(
            {
                "key": f"b{index}",
                "label": label,
                "min_cr": _cr_text(low) if low is not None else None,
                "max_cr": _cr_text(high) if high is not None else None,
            }
        )
    return brackets


def bracket_index(amount_rupees: Decimal, edges_rupees: list[Decimal]) -> int:
    """Index into ``bracket_defs``; an amount on an edge goes to the bracket above it."""
    return bisect_right(edges_rupees, amount_rupees)


def _empty_cell() -> dict:
    return {"count": 0, "value": Decimal(0)}


def _cell_json(cell: dict) -> dict:
    return {"count": cell["count"], "value_cr": _to_cr(cell["value"])}


def _scheme_options(scoped) -> tuple[list[dict], dict]:
    rows = (
        scoped.filter(scheme__isnull=False)
        .values("scheme_id")
        .annotate(count=Count("pk"))
        .order_by()
    )
    counts = {row["scheme_id"]: row["count"] for row in rows}
    schemes = [
        {
            "id": scheme.id,
            "code": scheme.code,
            "label": _scheme_label(scheme),
            "count": counts.get(scheme.id, 0),
        }
        for scheme in Scheme.objects.filter(pk__in=counts)
    ]
    schemes.sort(key=lambda item: (-item["count"], item["label"].casefold()))
    return schemes, counts


def bracket_summary(projects, basis_key: str, edges: list[Decimal]) -> dict:
    """Counts and values of ``projects`` per bracket, status and scheme."""
    basis = BASES[basis_key]
    defs = bracket_defs(edges)
    keys = [item["key"] for item in defs] + [MISSING_KEY]
    edges_rupees = [edge * CR_TO_RUPEES for edge in edges]
    large_rupees = LARGE_PROJECT_CR * CR_TO_RUPEES

    cells = {key: {status: _empty_cell() for status in STATUS_KEYS} for key in keys}
    schemes = {}
    total = 0
    with_amount = 0
    value = Decimal(0)
    large = _empty_cell()

    rows = (
        projects.annotate(bracket_amount=basis.expression())
        .values_list("scheme_id", "status", "bracket_amount")
        .order_by()
    )
    for scheme_id, status, amount in rows:
        total += 1
        if amount is None:
            key = MISSING_KEY
            amount = Decimal(0)
        else:
            amount = Decimal(amount)
            key = defs[bracket_index(amount, edges_rupees)]["key"]
            with_amount += 1
            value += amount
            if amount >= large_rupees:
                large["count"] += 1
                large["value"] += amount
        cell = cells[key][status_bucket(status)]
        cell["count"] += 1
        cell["value"] += amount
        scheme_cells = schemes.setdefault(
            scheme_id, {k: _empty_cell() for k in keys}
        )
        scheme_cells[key]["count"] += 1
        scheme_cells[key]["value"] += amount

    brackets = []
    for item in [*defs, {"key": MISSING_KEY, "label": MISSING_LABEL}]:
        by_status = cells[item["key"]]
        count = sum(cell["count"] for cell in by_status.values())
        bracket_value = sum((cell["value"] for cell in by_status.values()), Decimal(0))
        brackets.append(
            {
                "key": item["key"],
                "label": item["label"],
                "min_cr": item.get("min_cr"),
                "max_cr": item.get("max_cr"),
                "missing": item["key"] == MISSING_KEY,
                "count": count,
                "value_cr": _to_cr(bracket_value),
                "count_pct": _pct(count, total),
                "value_pct": _pct(bracket_value, value),
                "status": {
                    status: _cell_json(by_status[status]) for status in STATUS_KEYS
                },
            }
        )

    labels = {
        scheme.id: _scheme_label(scheme)
        for scheme in Scheme.objects.filter(pk__in=[k for k in schemes if k])
    }
    matrix = []
    for scheme_id, scheme_cells in schemes.items():
        matrix.append(
            {
                "id": scheme_id,
                "label": labels.get(scheme_id, "No scheme") if scheme_id else "No scheme",
                "total": sum(cell["count"] for cell in scheme_cells.values()),
                "value_cr": _to_cr(
                    sum((cell["value"] for cell in scheme_cells.values()), Decimal(0))
                ),
                "cells": {key: _cell_json(cell) for key, cell in scheme_cells.items()},
            }
        )
    # Biggest schemes first; "No scheme" always last.
    matrix.sort(key=lambda row: (row["id"] is None, -row["total"], row["label"].casefold()))

    return {
        "brackets": brackets,
        "scheme_matrix": matrix,
        "summary": {
            "total": total,
            "value_cr": _to_cr(value),
            "with_amount": with_amount,
            "coverage_pct": _pct(with_amount, total),
            "large_threshold_cr": _cr_text(LARGE_PROJECT_CR),
            "large_count": large["count"],
            "large_count_pct": _pct(large["count"], total),
            "large_value_cr": _to_cr(large["value"]),
            "large_value_pct": _pct(large["value"], value),
        },
    }


@csrf_exempt
@require_GET
def amount_bracket_dashboard(request):
    scoped = apply_project_scope(master_base_qs(), request)
    schemes, scheme_counts = _scheme_options(scoped)
    districts = [
        {"id": district.id, "name": district.name_en}
        for district in apply_district_scope(District.objects.all(), request).order_by(
            "name_en"
        )
    ]

    basis_key = request.GET.get("basis")
    if basis_key not in BASES:
        basis_key = DEFAULT_BASIS
    include_dropped = bool(parse_bool(request.GET.get("include_dropped"), False))
    scheme_id = _parse_id(request.GET.get("scheme"))
    if scheme_id not in scheme_counts:
        scheme_id = None
    district_id = _parse_id(request.GET.get("district"))

    projects = scoped
    scheme = None
    if scheme_id:
        scheme = Scheme.objects.get(pk=scheme_id)
        projects = projects.filter(scheme_id=scheme_id)
    if district_id:
        projects = projects.filter(district_id=district_id)
    dropped = projects.filter(status=ProjectStatus.DROPPED).count()
    if not include_dropped:
        projects = projects.exclude(status=ProjectStatus.DROPPED)

    edges = amount_bracket_edges()
    return JsonResponse(
        {
            "schemes": schemes,
            "districts": districts,
            "scheme": (
                {"id": scheme.id, "code": scheme.code, "label": _scheme_label(scheme)}
                if scheme
                else None
            ),
            "district": district_id,
            "basis": basis_key,
            "bases": [{"key": key, "label": item.label} for key, item in BASES.items()],
            "include_dropped": include_dropped,
            "dropped_count": dropped,
            "edges_cr": [_cr_text(edge) for edge in edges],
            "statuses": [{"key": key, "label": label} for key, label in STATUS_ORDER],
            **bracket_summary(projects, basis_key, edges),
        }
    )


# --- Opening a bar in the Projects register --------------------------------------


def _parse_cr(text: str) -> Decimal | None:
    if not text:
        return None
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError):
        raise ValueError(text)
    if not value.is_finite() or value < 0 or value > MAX_AMOUNT_BRACKET_EDGE_CR:
        raise ValueError(text)
    return value


def parse_amount_band(raw) -> dict | None:
    """``basis:min:max`` in crore (either side may be empty) or ``basis:missing``.

    ``min`` is included and ``max`` is not, the same as the dashboard brackets.
    Returns None for anything else, so a bad link shows the whole list, not an error.
    """
    parts = str(raw or "").split(":")
    if len(parts) < 2 or parts[0] not in BASES:
        return None
    basis = parts[0]
    if parts[1] == MISSING_KEY and len(parts) == 2:
        return {"basis": basis, "missing": True, "min": None, "max": None}
    if len(parts) != 3:
        return None
    try:
        low, high = _parse_cr(parts[1]), _parse_cr(parts[2])
    except ValueError:
        return None
    if low is None and high is None:
        return None
    if low is not None and high is not None and low >= high:
        return None
    return {"basis": basis, "missing": False, "min": low, "max": high}


def apply_amount_filters(projects, request):
    """Narrow ``projects`` to the amount bracket and dropped setting of a dashboard click."""
    band = parse_amount_band(request.GET.get("amount_band"))
    if band:
        projects = projects.alias(dash_amount=BASES[band["basis"]].expression())
        if band["missing"]:
            projects = projects.filter(dash_amount__isnull=True)
        else:
            if band["min"] is not None:
                projects = projects.filter(dash_amount__gte=band["min"] * CR_TO_RUPEES)
            if band["max"] is not None:
                projects = projects.filter(dash_amount__lt=band["max"] * CR_TO_RUPEES)
    if parse_bool(request.GET.get("exclude_dropped"), False):
        projects = projects.exclude(status=ProjectStatus.DROPPED)
    return projects


def amount_filter_labels(request) -> list[dict]:
    labels = []
    band = parse_amount_band(request.GET.get("amount_band"))
    if band:
        basis = BASES[band["basis"]].label
        if band["missing"]:
            text = f"{basis} not entered"
        elif band["min"] is None:
            text = f"{basis} < {_cr_text(band['max'])} Cr"
        elif band["max"] is None:
            text = f"{basis} ≥ {_cr_text(band['min'])} Cr"
        else:
            text = f"{basis} {_cr_text(band['min'])} – {_cr_text(band['max'])} Cr"
        labels.append({"param": "amount_band", "label": text})
    if parse_bool(request.GET.get("exclude_dropped"), False):
        labels.append({"param": "exclude_dropped", "label": "Dropped excluded"})
    return labels
