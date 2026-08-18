from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from core_app.features.gpms.masters.models import (
    AssemblySegment,
    Block,
    Contractor,
    Department,
    District,
    DistrictWork,
    MainCategory,
    WorkName,
)
from core_app.features.gpms.utils.view_helpers import (
    active_model_fields,
    method_not_allowed,
    parse_bool,
    parse_request_body,
)


def _serialize_district_work(obj):
    data = active_model_fields(obj)
    data.update({"code": obj.code, "name": obj.name})
    return data


def _serialize_district(obj):
    data = active_model_fields(obj)
    data.update({"name": obj.name})
    return data


def _serialize_assembly_segment(obj):
    data = active_model_fields(obj)
    data.update(
        {
            "district_id": obj.district_id,
            "district_name": obj.district.name,
            "name": obj.name,
        }
    )
    return data


def _serialize_block(obj):
    data = active_model_fields(obj)
    data.update(
        {
            "district_id": obj.district_id,
            "district_name": obj.district.name,
            "name": obj.name,
        }
    )
    return data


def _serialize_main_category(obj):
    data = active_model_fields(obj)
    data.update({"name": obj.name})
    return data


def _serialize_work_name(obj):
    data = active_model_fields(obj)
    data.update(
        {
            "district_work_id": obj.district_work_id,
            "district_work_name": obj.district_work.name,
            "name": obj.name,
        }
    )
    return data


def _serialize_contractor(obj):
    data = active_model_fields(obj)
    data.update({"code": obj.code, "name": obj.name})
    return data


def _serialize_department(obj):
    data = active_model_fields(obj)
    data.update(
        {
            "name": obj.name,
            "district_id": obj.district_id,
            "district_name": obj.district.name if obj.district else None,
        }
    )
    return data


def _active_queryset(model, request):
    queryset = model.objects.all().order_by("name")
    if request.GET.get("active_only", "true").lower() != "false":
        queryset = queryset.filter(is_active=True)
    return queryset


@csrf_exempt
@require_GET
def district_work_list(request):
    items = [_serialize_district_work(obj) for obj in _active_queryset(DistrictWork, request)]
    return JsonResponse({"district_works": items}, safe=False)


@login_required
@csrf_exempt
def district_work_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)
    obj = DistrictWork.objects.create(
        code=payload.get("code"),
        name=payload.get("name"),
        is_active=parse_bool(payload.get("is_active"), default=True),
    )
    return JsonResponse({"message": "District work created successfully", "id": obj.id})


@login_required
@csrf_exempt
def district_work_update_api(request, district_work_id):
    if request.method != "POST":
        return method_not_allowed()
    obj = get_object_or_404(DistrictWork, id=district_work_id)
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)
    if payload.get("code") is not None:
        obj.code = payload.get("code")
    if payload.get("name") is not None:
        obj.name = payload.get("name")
    if payload.get("is_active") is not None:
        obj.is_active = parse_bool(payload.get("is_active"))
    obj.save()
    return JsonResponse({"message": "District work updated successfully"})


@csrf_exempt
@require_GET
def district_list(request):
    items = [_serialize_district(obj) for obj in _active_queryset(District, request)]
    return JsonResponse({"districts": items}, safe=False)


@login_required
@csrf_exempt
def district_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)
    obj = District.objects.create(
        name=payload.get("name"),
        is_active=parse_bool(payload.get("is_active"), default=True),
    )
    return JsonResponse({"message": "District created successfully", "id": obj.id})


@login_required
@csrf_exempt
def district_update_api(request, district_id):
    if request.method != "POST":
        return method_not_allowed()
    obj = get_object_or_404(District, id=district_id)
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)
    if payload.get("name") is not None:
        obj.name = payload.get("name")
    if payload.get("is_active") is not None:
        obj.is_active = parse_bool(payload.get("is_active"))
    obj.save()
    return JsonResponse({"message": "District updated successfully"})


@csrf_exempt
@require_GET
def assembly_segment_list(request):
    queryset = AssemblySegment.objects.select_related("district").order_by("name")
    if request.GET.get("active_only", "true").lower() != "false":
        queryset = queryset.filter(is_active=True)
    if district_id := request.GET.get("district_id"):
        queryset = queryset.filter(district_id=district_id)
    items = [_serialize_assembly_segment(obj) for obj in queryset]
    return JsonResponse({"assembly_segments": items}, safe=False)


@login_required
@csrf_exempt
def assembly_segment_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)
    obj = AssemblySegment.objects.create(
        district_id=payload.get("district_id"),
        name=payload.get("name"),
        is_active=parse_bool(payload.get("is_active"), default=True),
    )
    return JsonResponse({"message": "Assembly segment created successfully", "id": obj.id})


@csrf_exempt
@require_GET
def block_list(request):
    queryset = Block.objects.select_related("district").order_by("name")
    if request.GET.get("active_only", "true").lower() != "false":
        queryset = queryset.filter(is_active=True)
    if district_id := request.GET.get("district_id"):
        queryset = queryset.filter(district_id=district_id)
    items = [_serialize_block(obj) for obj in queryset]
    return JsonResponse({"blocks": items}, safe=False)


@login_required
@csrf_exempt
def block_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)
    obj = Block.objects.create(
        district_id=payload.get("district_id"),
        name=payload.get("name"),
        is_active=parse_bool(payload.get("is_active"), default=True),
    )
    return JsonResponse({"message": "Block created successfully", "id": obj.id})


@csrf_exempt
@require_GET
def main_category_list(request):
    items = [_serialize_main_category(obj) for obj in _active_queryset(MainCategory, request)]
    return JsonResponse({"main_categories": items}, safe=False)


@login_required
@csrf_exempt
def main_category_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)
    obj = MainCategory.objects.create(
        name=payload.get("name"),
        is_active=parse_bool(payload.get("is_active"), default=True),
    )
    return JsonResponse({"message": "Main category created successfully", "id": obj.id})


@csrf_exempt
@require_GET
def work_name_list(request):
    queryset = WorkName.objects.select_related("district_work").order_by("name")
    if request.GET.get("active_only", "true").lower() != "false":
        queryset = queryset.filter(is_active=True)
    if district_work_id := request.GET.get("district_work_id"):
        queryset = queryset.filter(district_work_id=district_work_id)
    items = [_serialize_work_name(obj) for obj in queryset]
    return JsonResponse({"work_names": items}, safe=False)


@login_required
@csrf_exempt
def work_name_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)
    obj = WorkName.objects.create(
        district_work_id=payload.get("district_work_id"),
        name=payload.get("name"),
        is_active=parse_bool(payload.get("is_active"), default=True),
    )
    return JsonResponse({"message": "Work name created successfully", "id": obj.id})


@csrf_exempt
@require_GET
def contractor_list(request):
    items = [_serialize_contractor(obj) for obj in _active_queryset(Contractor, request)]
    return JsonResponse({"contractors": items}, safe=False)


@login_required
@csrf_exempt
def contractor_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)
    obj = Contractor.objects.create(
        code=payload.get("code"),
        name=payload.get("name"),
        is_active=parse_bool(payload.get("is_active"), default=True),
    )
    return JsonResponse({"message": "Contractor created successfully", "id": obj.id})


@csrf_exempt
@require_GET
def department_list(request):
    queryset = Department.objects.select_related("district").order_by("name")
    if request.GET.get("active_only", "true").lower() != "false":
        queryset = queryset.filter(is_active=True)
    if district_id := request.GET.get("district_id"):
        queryset = queryset.filter(district_id=district_id)
    items = [_serialize_department(obj) for obj in queryset]
    return JsonResponse({"departments": items}, safe=False)


@login_required
@csrf_exempt
def department_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)
    obj = Department.objects.create(
        name=payload.get("name"),
        district_id=payload.get("district_id"),
        is_active=parse_bool(payload.get("is_active"), default=True),
    )
    return JsonResponse({"message": "Department created successfully", "id": obj.id})
