from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from core_app.features.gpms.billing.models import Bill
from core_app.features.gpms.execution.models import BOQItem, ProgressUpdate, WorkStartDetail
from core_app.features.gpms.field_ops.models import FieldReport, HindranceRegister
from core_app.features.gpms.pre_construction.models import (
    AdministrativeApproval,
    DPRDetail,
    Estimation,
    WorkOrder,
)
from core_app.features.gpms.utils.view_helpers import (
    aware_datetime,
    base_timestamps,
    method_not_allowed,
    parse_date_value,
    parse_decimal,
    parse_int,
    parse_request_body,
    serialize_date,
    serialize_datetime,
    serialize_decimal,
)


def _project_filter(queryset, request):
    if project_id := request.GET.get("project_id"):
        queryset = queryset.filter(project_id=project_id)
    return queryset


def _submittable_fields(obj):
    data = base_timestamps(obj)
    data.update(
        {
            "id": obj.id,
            "project_id": obj.project_id,
            "status": obj.status,
            "submitted_at": serialize_datetime(obj.submitted_at),
            "created_by_id": obj.created_by_id,
            "is_active": getattr(obj, "is_active", True),
        }
    )
    return data


@csrf_exempt
@require_GET
def estimation_list(request):
    queryset = Estimation.objects.select_related("project").order_by("-created_date")
    queryset = _project_filter(queryset, request)
    estimations = [
        {
            **_submittable_fields(obj),
            "boq_file_s3_key": obj.boq_file_s3_key,
            "total_boq_value": serialize_decimal(obj.total_boq_value),
            "supporting_document_s3_key": obj.supporting_document_s3_key,
        }
        for obj in queryset
    ]
    return JsonResponse({"estimations": estimations}, safe=False)


@login_required
@csrf_exempt
def estimation_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    estimation = Estimation.objects.create(
        project_id=payload.get("project_id"),
        boq_file_s3_key=payload.get("boq_file_s3_key"),
        total_boq_value=parse_decimal(payload.get("total_boq_value")),
        supporting_document_s3_key=payload.get("supporting_document_s3_key"),
        status=payload.get("status", "draft"),
        created_by=request.user if request.user.is_authenticated else None,
    )
    project = estimation.project
    project.boq_amount = estimation.total_boq_value
    project.save(update_fields=["boq_amount", "updated_date"])
    return JsonResponse({"message": "Estimation created successfully", "id": estimation.id})


@csrf_exempt
@require_GET
def bill_list(request):
    queryset = Bill.objects.select_related("project").order_by("-created_date")
    queryset = _project_filter(queryset, request)
    bills = [
        {
            **_submittable_fields(obj),
            "bill_number": obj.bill_number,
            "bill_type": obj.bill_type,
            "ra_bill_no": obj.ra_bill_no,
            "submitted_date": serialize_date(obj.submitted_date),
            "payment_date": serialize_date(obj.payment_date),
            "gross_value": serialize_decimal(obj.gross_value),
            "net_payable_amount": serialize_decimal(obj.net_payable_amount),
            "forwarded_to_finance_date": serialize_date(obj.forwarded_to_finance_date),
        }
        for obj in queryset
    ]
    return JsonResponse({"bills": bills}, safe=False)


@login_required
@csrf_exempt
def bill_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    bill = Bill.objects.create(
        project_id=payload.get("project_id"),
        bill_number=payload.get("bill_number"),
        bill_type=payload.get("bill_type"),
        ra_bill_no=parse_int(payload.get("ra_bill_no")),
        submitted_date=parse_date_value(payload.get("submitted_date")),
        amount_to_finance_date=parse_date_value(payload.get("amount_to_finance_date")),
        payment_date=parse_date_value(payload.get("payment_date")),
        gross_value=parse_decimal(payload.get("gross_value")),
        cheque_value=parse_decimal(payload.get("cheque_value")),
        paid_amount=parse_decimal(payload.get("paid_amount")),
        sum_of_additions=parse_decimal(payload.get("sum_of_additions")) or 0,
        sum_of_deductions=parse_decimal(payload.get("sum_of_deductions")) or 0,
        net_payable_amount=parse_decimal(payload.get("net_payable_amount")),
        forwarded_to_finance_date=parse_date_value(
            payload.get("forwarded_to_finance_date")
        ),
        status=payload.get("status", "draft"),
        created_by=request.user if request.user.is_authenticated else None,
    )
    return JsonResponse({"message": "Bill created successfully", "id": bill.id})


@csrf_exempt
@require_GET
def boq_item_list(request):
    queryset = BOQItem.objects.select_related("project").order_by("boq_item_number")
    queryset = _project_filter(queryset, request)
    items = [
        {
            **base_timestamps(obj),
            "id": obj.id,
            "project_id": obj.project_id,
            "boq_item_number": obj.boq_item_number,
            "description": obj.description,
            "uom": obj.uom,
            "rate": serialize_decimal(obj.rate),
            "approved_quantity": serialize_decimal(obj.approved_quantity),
            "approved_amount": serialize_decimal(obj.approved_amount),
        }
        for obj in queryset
    ]
    return JsonResponse({"boq_items": items}, safe=False)


@csrf_exempt
@require_GET
def progress_update_list(request):
    queryset = ProgressUpdate.objects.select_related("project", "boq_item").order_by(
        "-created_date"
    )
    queryset = _project_filter(queryset, request)
    updates = [
        {
            **_submittable_fields(obj),
            "boq_item_id": obj.boq_item_id,
            "boq_item_number": obj.boq_item.boq_item_number,
            "previous_physical_progress_percent": serialize_decimal(
                obj.previous_physical_progress_percent
            ),
            "entered_progress_percent": serialize_decimal(obj.entered_progress_percent),
            "current_executed_quantity": serialize_decimal(obj.current_executed_quantity),
            "generated_amount": serialize_decimal(obj.generated_amount),
        }
        for obj in queryset
    ]
    return JsonResponse({"progress_updates": updates}, safe=False)


@csrf_exempt
@require_GET
def field_report_list(request):
    queryset = FieldReport.objects.select_related("project").order_by("-reported_at")
    queryset = _project_filter(queryset, request)
    reports = [
        {
            **base_timestamps(obj),
            "id": obj.id,
            "project_id": obj.project_id,
            "project_code": obj.project.project_code,
            "project_name": obj.project.project_name,
            "reference_number": obj.reference_number,
            "status": obj.status,
            "physical_status": obj.physical_status,
            "description": obj.description,
            "document_s3_key": obj.document_s3_key,
            "reported_at": serialize_datetime(obj.reported_at),
        }
        for obj in queryset
    ]
    return JsonResponse({"field_reports": reports}, safe=False)


@login_required
@csrf_exempt
def field_report_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    report = FieldReport.objects.create(
        project_id=payload.get("project_id"),
        reference_number=payload.get("reference_number"),
        status=payload.get("status"),
        physical_status=payload.get("physical_status"),
        description=payload.get("description"),
        document_s3_key=payload.get("document_s3_key"),
        reported_at=aware_datetime(payload.get("reported_at")) or timezone.now(),
        created_by=request.user if request.user.is_authenticated else None,
    )
    return JsonResponse({"message": "Field report created successfully", "id": report.id})


@csrf_exempt
@require_GET
def hindrance_register_list(request):
    queryset = HindranceRegister.objects.select_related("project").order_by(
        "-date_of_occurrence"
    )
    queryset = _project_filter(queryset, request)
    registers = [
        {
            **base_timestamps(obj),
            "id": obj.id,
            "project_id": obj.project_id,
            "project_code": obj.project.project_code,
            "project_name": obj.project.project_name,
            "reference_number": obj.reference_number,
            "nature_of_hindrance": obj.nature_of_hindrance,
            "date_of_occurrence": serialize_date(obj.date_of_occurrence),
            "date_of_clearance": serialize_date(obj.date_of_clearance),
            "days_applied_by_agency": obj.days_applied_by_agency,
            "days_recommended_by_engineer": obj.days_recommended_by_engineer,
            "overlapping_period": obj.overlapping_period,
            "remarks": obj.remarks,
        }
        for obj in queryset
    ]
    return JsonResponse({"hindrance_registers": registers}, safe=False)


@login_required
@csrf_exempt
def hindrance_register_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    register = HindranceRegister.objects.create(
        project_id=payload.get("project_id"),
        reference_number=payload.get("reference_number"),
        nature_of_hindrance=payload.get("nature_of_hindrance"),
        date_of_occurrence=parse_date_value(payload.get("date_of_occurrence")),
        date_of_clearance=parse_date_value(payload.get("date_of_clearance")),
        days_applied_by_agency=parse_int(payload.get("days_applied_by_agency")),
        days_recommended_by_engineer=parse_int(payload.get("days_recommended_by_engineer")),
        overlapping_period=payload.get("overlapping_period"),
        remarks=payload.get("remarks"),
        created_by=request.user if request.user.is_authenticated else None,
    )
    return JsonResponse(
        {"message": "Hindrance register entry created successfully", "id": register.id}
    )


@login_required
@csrf_exempt
def work_start_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    detail = WorkStartDetail.objects.create(
        project_id=payload.get("project_id"),
        agreement_amount=parse_decimal(payload.get("agreement_amount")),
        date_of_start=parse_date_value(payload.get("date_of_start")),
        duration=parse_int(payload.get("duration")),
        date_of_completion=parse_date_value(payload.get("date_of_completion")),
        dlp_start_date=parse_date_value(payload.get("dlp_start_date")),
        dlp_period_months=parse_int(payload.get("dlp_period_months")),
        dlp_end_date=parse_date_value(payload.get("dlp_end_date")),
        procurement_file_s3_key=payload.get("procurement_file_s3_key"),
        note_title=payload.get("note_title"),
        started_at=timezone.now(),
        created_by=request.user if request.user.is_authenticated else None,
    )
    return JsonResponse({"message": "Work start details saved successfully", "id": detail.id})


def _serialize_administrative_approval(obj):
    return {
        **_submittable_fields(obj),
        "approval_number": obj.approval_number,
        "amount": serialize_decimal(obj.amount),
        "approval_date": serialize_date(obj.approval_date),
        "document_s3_key": obj.document_s3_key,
    }


def _stage_list(queryset, response_key, serializer):
    return JsonResponse(
        {response_key: [serializer(obj) for obj in queryset]},
        safe=False,
    )


@csrf_exempt
@require_GET
def administrative_approval_list(request):
    queryset = AdministrativeApproval.objects.select_related("project").order_by("-approval_date")
    queryset = _project_filter(queryset, request)
    return _stage_list(queryset, "administrative_approvals", _serialize_administrative_approval)


@csrf_exempt
@require_GET
def dpr_detail_list(request):
    queryset = DPRDetail.objects.select_related("project").order_by("-dpr_date")
    queryset = _project_filter(queryset, request)

    def serialize(obj):
        return {
            **_submittable_fields(obj),
            "dpr_amount": serialize_decimal(obj.dpr_amount),
            "dpr_date": serialize_date(obj.dpr_date),
            "document_s3_key": obj.document_s3_key,
        }

    return _stage_list(queryset, "dpr_details", serialize)


@csrf_exempt
@require_GET
def work_order_list(request):
    queryset = WorkOrder.objects.select_related("project").order_by("-work_order_date")
    queryset = _project_filter(queryset, request)

    def serialize(obj):
        return {
            **_submittable_fields(obj),
            "work_order_number": obj.work_order_number,
            "work_order_date": serialize_date(obj.work_order_date),
            "is_land_available": obj.is_land_available,
            "document_s3_key": obj.document_s3_key,
        }

    return _stage_list(queryset, "work_orders", serialize)
