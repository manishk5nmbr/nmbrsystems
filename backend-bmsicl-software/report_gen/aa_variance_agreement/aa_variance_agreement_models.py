"""
Compatibility exports only.
All actual database models remain in report_gen.models.
"""

from report_gen.models import (
    Project,
    Scheme,
    District,
    AdministrativeApproval,
    AdministrativeRevision,
    ProjectAgreement,
)

__all__ = [
    "Project",
    "Scheme",
    "District",
    "AdministrativeApproval",
    "AdministrativeRevision",
    "ProjectAgreement",
]