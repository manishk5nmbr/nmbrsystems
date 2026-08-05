from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from BMSICL.constants import ProjectStatus
from core_app.features.gpms.masters.models import DistrictWork
from core_app.features.gpms.projects.models import Project, ProjectImage
from core_app.features.gpms.utils.project_utils import ProjectUtils
from core_app.features.gpms.utils.view_helpers import (
    base_timestamps,
    method_not_allowed,
    parse_decimal,
    parse_int,
    parse_request_body,
    serialize_datetime,
    serialize_decimal,
)


def _serialize_project(project, include_detail=False):
    data = {
        "id": project.id,
        "project_code": project.project_code,
        "project_name": project.project_name,
        "district_work_id": project.district_work_id,
        "district_work_name": project.district_work.name,
        "work_name_id": project.work_name_id,
        "work_name_label": project.work_name.name if project.work_name else None,
        "main_category_id": project.main_category_id,
        "main_category_name": project.main_category.name,
        "ta_amount": serialize_decimal(project.ta_amount),
        "boq_amount": serialize_decimal(project.boq_amount),
        "locality": project.locality,
        "district_id": project.district_id,
        "district_name": project.district.name,
        "assembly_segment_id": project.assembly_segment_id,
        "assembly_segment_name": (
            project.assembly_segment.name if project.assembly_segment else None
        ),
        "block_id": project.block_id,
        "block_name": project.block.name if project.block else None,
        "department_id": project.department_id,
        "department_name": project.department.name if project.department else None,
        "current_status": project.current_status,
        "status_label": project.get_current_status_display(),
        "physical_progress_percent": serialize_decimal(project.physical_progress_percent),
        "financial_progress_percent": serialize_decimal(project.financial_progress_percent),
        "created_date": serialize_datetime(project.created_date),
        "updated_date": serialize_datetime(project.updated_date),
    }
    if include_detail:
        data.update(
            {
                "village_panchayat": project.village_panchayat,
                "gps_address": project.gps_address,
                "latitude": serialize_decimal(project.latitude),
                "longitude": serialize_decimal(project.longitude),
                "main_document_s3_key": project.main_document_s3_key,
                "images": [
                    {
                        "id": image.id,
                        "s3_key": image.s3_key,
                        "file_name": image.file_name,
                        "file_size_bytes": image.file_size_bytes,
                        "uploaded_at": serialize_datetime(image.uploaded_at),
                    }
                    for image in project.images.all()
                ],
            }
        )
    return data


def _project_queryset():
    return Project.objects.select_related(
        "district_work",
        "work_name",
        "main_category",
        "district",
        "assembly_segment",
        "block",
        "department",
    ).prefetch_related("images")


def _filter_projects(request):
    queryset = _project_queryset().order_by("-created_date")
    if current_status := request.GET.get("current_status"):
        queryset = queryset.filter(current_status=current_status)
    if district_id := request.GET.get("district_id"):
        queryset = queryset.filter(district_id=district_id)
    if district_work_id := request.GET.get("district_work_id"):
        queryset = queryset.filter(district_work_id=district_work_id)
    if main_category_id := request.GET.get("main_category_id"):
        queryset = queryset.filter(main_category_id=main_category_id)
    if search := request.GET.get("search"):
        queryset = queryset.filter(project_name__icontains=search) | queryset.filter(
            project_code__icontains=search
        )
    return queryset


@csrf_exempt
@require_GET
def project_list(request):
    projects = [_serialize_project(project) for project in _filter_projects(request)]
    return JsonResponse({"projects": projects}, safe=False)


@csrf_exempt
@require_GET
def project_detail_api(request, project_id):
    project = get_object_or_404(_project_queryset(), id=project_id)
    return JsonResponse({"project": _serialize_project(project, include_detail=True)})


@csrf_exempt
@require_GET
def project_info_list(request):
    projects = [_serialize_project(project) for project in _filter_projects(request)]
    return JsonResponse({"projects": projects}, safe=False)


@csrf_exempt
@require_GET
def project_tracker_list(request):
    queryset = _filter_projects(request).filter(
        current_status__in=[
            ProjectStatus.IN_PROGRESS,
            ProjectStatus.READY_TO_START,
            ProjectStatus.WORK_ORDER_SUBMITTED,
        ]
    )
    projects = [_serialize_project(project) for project in queryset]
    return JsonResponse({"projects": projects}, safe=False)


@login_required
@csrf_exempt
def project_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    district_work = get_object_or_404(DistrictWork, id=payload.get("district_work_id"))
    project_code = payload.get("project_code") or ProjectUtils.generate_project_code(
        district_work
    )

    project = Project.objects.create(
        project_code=project_code,
        district_work_id=payload.get("district_work_id"),
        work_name_id=payload.get("work_name_id"),
        project_name=payload.get("project_name"),
        main_category_id=payload.get("main_category_id"),
        ta_amount=parse_decimal(payload.get("ta_amount")),
        boq_amount=parse_decimal(payload.get("boq_amount")),
        locality=payload.get("locality"),
        district_id=payload.get("district_id"),
        assembly_segment_id=payload.get("assembly_segment_id"),
        block_id=payload.get("block_id"),
        village_panchayat=payload.get("village_panchayat"),
        gps_address=payload.get("gps_address"),
        latitude=parse_decimal(payload.get("latitude")),
        longitude=parse_decimal(payload.get("longitude")),
        department_id=payload.get("department_id"),
        current_status=payload.get("current_status", ProjectStatus.REGISTERED),
        main_document_s3_key=payload.get("main_document_s3_key"),
        created_by=request.user if request.user.is_authenticated else None,
    )
    return JsonResponse({"message": "Project created successfully", "id": project.id})


@login_required
@csrf_exempt
def project_update_api(request, project_id):
    if request.method != "POST":
        return method_not_allowed()
    project = get_object_or_404(Project, id=project_id)
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    field_map = {
        "project_name": "project_name",
        "locality": "locality",
        "village_panchayat": "village_panchayat",
        "gps_address": "gps_address",
        "main_document_s3_key": "main_document_s3_key",
        "current_status": "current_status",
    }
    for payload_key, model_field in field_map.items():
        if payload.get(payload_key) is not None:
            setattr(project, model_field, payload.get(payload_key))

    fk_map = {
        "work_name_id": "work_name_id",
        "main_category_id": "main_category_id",
        "district_id": "district_id",
        "assembly_segment_id": "assembly_segment_id",
        "block_id": "block_id",
        "department_id": "department_id",
    }
    for payload_key, model_field in fk_map.items():
        if payload.get(payload_key) is not None:
            setattr(project, model_field, payload.get(payload_key))

    decimal_map = {
        "ta_amount": "ta_amount",
        "boq_amount": "boq_amount",
        "latitude": "latitude",
        "longitude": "longitude",
        "physical_progress_percent": "physical_progress_percent",
        "financial_progress_percent": "financial_progress_percent",
    }
    for payload_key, model_field in decimal_map.items():
        if payload.get(payload_key) is not None:
            setattr(project, model_field, parse_decimal(payload.get(payload_key)))

    project.save()
    return JsonResponse({"message": "Project updated successfully"})


@csrf_exempt
@require_GET
def project_image_list(request):
    queryset = ProjectImage.objects.select_related("project").order_by("uploaded_at")
    if project_id := request.GET.get("project_id"):
        queryset = queryset.filter(project_id=project_id)
    images = [
        {
            "id": image.id,
            "project_id": image.project_id,
            "s3_key": image.s3_key,
            "file_name": image.file_name,
            "file_size_bytes": image.file_size_bytes,
            "uploaded_at": serialize_datetime(image.uploaded_at),
            **base_timestamps(image),
        }
        for image in queryset
    ]
    return JsonResponse({"project_images": images}, safe=False)


@login_required
@csrf_exempt
def project_image_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_request_body(request)
    if payload is None:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    project_id = payload.get("project_id")
    if not project_id:
        return JsonResponse({"error": "project_id is required"}, status=400)
    if ProjectImage.objects.filter(project_id=project_id).count() >= 20:
        return JsonResponse({"error": "Maximum 20 project images allowed."}, status=400)

    image = ProjectImage.objects.create(
        project_id=project_id,
        s3_key=payload.get("s3_key"),
        file_name=payload.get("file_name"),
        file_size_bytes=parse_int(payload.get("file_size_bytes")),
    )
    return JsonResponse({"message": "Project image created successfully", "id": image.id})
