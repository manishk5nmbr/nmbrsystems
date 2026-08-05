from datetime import datetime

from core_app.features.gpms.projects.models import Project


class ProjectUtils:
    @staticmethod
    def generate_project_code(district_work) -> str:
        """
        Generate a project code in the format PREFIX/SERIAL/FISCAL_YEAR.
        Example: MPL/1492/2023-27
        """
        prefix = district_work.code.upper() if district_work.code else "PRJ"
        fiscal_year = ProjectUtils._current_fiscal_year()
        serial = (
            Project.objects.filter(
                district_work=district_work,
                project_code__contains=f"/{fiscal_year}",
            ).count()
            + 1
        )
        return f"{prefix}/{serial}/{fiscal_year}"

    @staticmethod
    def _current_fiscal_year() -> str:
        today = datetime.now()
        if today.month >= 4:
            start_year = today.year
            end_year = today.year + 1
        else:
            start_year = today.year - 1
            end_year = today.year
        return f"{start_year}-{str(end_year)[-2:]}"
