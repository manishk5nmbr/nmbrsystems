"""S3-compatible relative keys under MEDIA_ROOT.

Inner folders are fixed here. The disk/S3 root comes from .env (media_root).
Stored names are {uuid}{ext}; the original filename lives in a CharField.
"""

from pathlib import Path
from uuid import uuid4

from django.utils.deconstruct import deconstructible

JPEG_ALIASES = {".jpeg"}


def file_extension(filename: str) -> str:
    ext = Path(filename or "").suffix.lower()[:12]
    if ext in JPEG_ALIASES:
        return ".jpg"
    return ext


def unique_filename(filename: str) -> str:
    return f"{uuid4().hex}{file_extension(filename)}"


def original_filename(filename: str) -> str:
    return Path(filename or "").name[:255]


def project_id_of(instance) -> str:
    pid = getattr(instance, "project_id", None)
    if pid:
        return str(pid)
    project = getattr(instance, "project", None)
    pk = getattr(project, "pk", None)
    if pk:
        return str(pk)
    for rel in ("progress", "progression", "event"):
        parent = getattr(instance, rel, None)
        if parent is None:
            continue
        pid = getattr(parent, "project_id", None)
        if pid:
            return str(pid)
        nested = getattr(parent, "project", None)
        pk = getattr(nested, "pk", None)
        if pk:
            return str(pk)
    return "unassigned"


@deconstructible
class MediaUploadTo:
    def __init__(self, template: str):
        self.template = template

    def __call__(self, instance, filename):
        return self.template.format(
            project_id=project_id_of(instance),
            agency_id=getattr(instance, "agency_id", None) or "new",
            name=unique_filename(filename),
        )

    def __eq__(self, other):
        return isinstance(other, MediaUploadTo) and self.template == other.template


planning_upload = MediaUploadTo("projects/proj_{project_id}/planning/{name}")
project_consultant_upload = MediaUploadTo(
    "projects/proj_{project_id}/consultants/appointment_letters/{name}"
)
project_event_image_upload = MediaUploadTo(
    "projects/proj_{project_id}/events/images/{name}"
)
project_event_attachment_upload = MediaUploadTo(
    "projects/proj_{project_id}/events/attachments/{name}"
)
dpr_upload = MediaUploadTo("projects/proj_{project_id}/dpr/{name}")
dpr_drawing_upload = MediaUploadTo("projects/proj_{project_id}/dpr/drawings/{name}")
boq_upload = MediaUploadTo("projects/proj_{project_id}/boq/{name}")
administrative_approval_upload = MediaUploadTo(
    "projects/proj_{project_id}/administrative_approval/{name}"
)
administrative_revision_upload = MediaUploadTo(
    "projects/proj_{project_id}/administrative_revision/{name}"
)
technical_approval_upload = MediaUploadTo(
    "projects/proj_{project_id}/technical_approval/{name}"
)
technical_revision_upload = MediaUploadTo(
    "projects/proj_{project_id}/technical_revision/{name}"
)
technical_revision_request_upload = MediaUploadTo(
    "projects/proj_{project_id}/technical_revision/request/{name}"
)
technical_sanction_upload = MediaUploadTo(
    "projects/proj_{project_id}/technical_sanction/{name}"
)
tender_upload = MediaUploadTo("projects/proj_{project_id}/tender/{name}")
tender_evaluation_upload = MediaUploadTo(
    "projects/proj_{project_id}/tender/evaluation/{name}"
)
tender_nit_upload = MediaUploadTo("projects/proj_{project_id}/tender/nit/{name}")
supplementary_agreement_upload = MediaUploadTo(
    "projects/proj_{project_id}/supplementary_agreement/{name}"
)
physical_progress_upload = MediaUploadTo(
    "projects/proj_{project_id}/physical_progress/{name}"
)
physical_progress_work_upload = MediaUploadTo(
    "projects/proj_{project_id}/physical_progress_work/{name}"
)
bills_upload = MediaUploadTo("projects/proj_{project_id}/bills/{name}")
agency_order_upload = MediaUploadTo("agencies/{agency_id}/orders/{name}")
profile_pic_upload = MediaUploadTo("profile_pics/{name}")
import_upload = MediaUploadTo("imports/{name}")
run_upload = MediaUploadTo("runs/{name}")
