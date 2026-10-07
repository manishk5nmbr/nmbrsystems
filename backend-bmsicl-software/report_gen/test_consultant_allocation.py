from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import skipUnless

from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase, override_settings
from openpyxl import Workbook

from authentication.models import User, UserAccess
from report_gen.consultant_allocation import (
    ConsultantAllocationError,
    allocate_next_design_consultant,
)
from report_gen.models import (
    ConsultantMaster,
    ConsultantType,
    District,
    ImportBatchStatus,
    Project,
    ProjectConsultantAllocation,
)
from report_gen.parser import parse_district_wise
from report_gen.services import apply_import_batch, create_import_batch


class RoundRobinConsultantAllocationTests(TestCase):
    def setUp(self):
        self.design_type, _ = ConsultantType.objects.get_or_create(
            name="Design Consultant",
            defaults={"is_active": True},
        )
        self.other_type, _ = ConsultantType.objects.get_or_create(
            name="Supervision Consultant",
            defaults={"is_active": True},
        )
        self.consultants = [
            ConsultantMaster.objects.create(
                name=f"Round Robin Consultant {serial_number}",
                consultant_type=self.design_type,
                serial_number=serial_number,
            )
            for serial_number in (10, 20, 30)
        ]
        ConsultantMaster.objects.create(
            name="Round Robin Supervision Consultant",
            consultant_type=self.other_type,
            serial_number=1,
        )
        self.projects = [
            Project.objects.create(
                project_name=f"Round Robin Project {number}",
                natural_key=f"round-robin-project-{number}",
            )
            for number in range(1, 5)
        ]

    def test_allocates_in_serial_order_then_wraps_to_first(self):
        assigned = [
            allocate_next_design_consultant(project)
            for project in self.projects[:3]
        ]
        wrapped = allocate_next_design_consultant(self.projects[3])

        self.assertEqual(
            [allocation.serial_number for allocation in assigned],
            [10, 20, 30],
        )
        self.assertEqual(wrapped.serial_number, 10)

    def test_denial_assigns_next_untried_consultant_and_links_history(self):
        first = allocate_next_design_consultant(self.projects[0])
        first.status = ProjectConsultantAllocation.Status.DENIED
        first.denial_reason = "Unavailable for the project."
        first.save(update_fields=["status", "denial_reason"])

        second = allocate_next_design_consultant(self.projects[0])
        second.status = ProjectConsultantAllocation.Status.DENIED
        second.denial_reason = "Schedule conflict."
        second.save(update_fields=["status", "denial_reason"])

        third = allocate_next_design_consultant(self.projects[0])

        self.assertEqual(
            [first.serial_number, second.serial_number, third.serial_number],
            [10, 20, 30],
        )
        self.assertEqual(second.reassigned_from_id, first.id)
        self.assertEqual(third.reassigned_from_id, second.id)
        self.assertEqual(third.attempt_number, 3)

    def test_returns_existing_pending_attempt_without_duplicate(self):
        first = allocate_next_design_consultant(self.projects[0])

        repeated = allocate_next_design_consultant(self.projects[0])

        self.assertEqual(repeated.pk, first.pk)
        self.assertEqual(
            ProjectConsultantAllocation.objects.filter(project=self.projects[0]).count(),
            1,
        )

    def test_does_not_reassign_to_consultant_already_tried(self):
        first = allocate_next_design_consultant(self.projects[0])
        first.status = ProjectConsultantAllocation.Status.DENIED
        first.denial_reason = "Unavailable for the project."
        first.save(update_fields=["status", "denial_reason"])
        second = allocate_next_design_consultant(self.projects[0])
        second.status = ProjectConsultantAllocation.Status.DENIED
        second.denial_reason = "Schedule conflict."
        second.save(update_fields=["status", "denial_reason"])
        third = allocate_next_design_consultant(self.projects[0])
        third.status = ProjectConsultantAllocation.Status.DENIED
        third.denial_reason = "Not available."
        third.save(update_fields=["status", "denial_reason"])

        with self.assertRaisesMessage(
            ConsultantAllocationError,
            "Every active Design Consultant has already been tried",
        ):
            allocate_next_design_consultant(self.projects[0])

        self.assertEqual(
            ProjectConsultantAllocation.objects.filter(project=self.projects[0]).count(),
            3,
        )

    def test_skips_inactive_design_consultants(self):
        self.consultants[0].is_active = False
        self.consultants[0].save(update_fields=["is_active"])

        allocation = allocate_next_design_consultant(self.projects[0])

        self.assertEqual(allocation.serial_number, 20)

    def test_requires_a_saved_project(self):
        unsaved_project = Project(project_name="Unsaved project")

        with self.assertRaisesMessage(
            ConsultantAllocationError,
            "Save the project before allocating",
        ):
            allocate_next_design_consultant(unsaved_project)


@skipUnless(
    connection.features.has_select_for_update,
    "The database backend does not support SELECT FOR UPDATE.",
)
class ConcurrentConsultantAllocationTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        design_type, _ = ConsultantType.objects.get_or_create(
            name="Design Consultant",
            defaults={"is_active": True},
        )
        self.consultants = [
            ConsultantMaster.objects.create(
                name=f"Concurrent Consultant {serial_number}",
                consultant_type=design_type,
                serial_number=serial_number,
            )
            for serial_number in (10, 20, 30)
        ]
        self.projects = [
            Project.objects.create(
                project_name=f"Concurrent Project {number}",
                natural_key=f"concurrent-project-{number}",
            )
            for number in range(1, 3)
        ]

    def test_concurrent_projects_receive_distinct_sequential_consultants(self):
        barrier = Barrier(2)

        def allocate(project_id):
            close_old_connections()
            try:
                project = Project.objects.get(pk=project_id)
                barrier.wait(timeout=10)
                return allocate_next_design_consultant(project).serial_number
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(allocate, project.pk) for project in self.projects
            ]
            serial_numbers = [future.result(timeout=20) for future in futures]

        self.assertEqual(sorted(serial_numbers), [10, 20])


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class ProjectCreationAllocationTests(TestCase):
    def setUp(self):
        self.design_type, _ = ConsultantType.objects.get_or_create(
            name="Design Consultant",
            defaults={"is_active": True},
        )
        self.consultant = ConsultantMaster.objects.create(
            name="Project Creation Allocation Consultant",
            consultant_type=self.design_type,
            serial_number=77,
        )
        self.next_consultant = ConsultantMaster.objects.create(
            name="Next Project Creation Allocation Consultant",
            consultant_type=self.design_type,
            serial_number=88,
        )
        self.district = District.objects.create(name_en="Allocation Create District")
        self.user = User.objects.create_user(
            username="allocation-project-create",
            email="allocation-project-create@example.com",
            role=User.Role.SU,
        )
        self.client.force_login(self.user)

    def test_project_master_creation_starts_allocation(self):
        response = self.client.post(
            "/api/app/report-gen/project-master/create/",
            {
                "district": self.district.name_en,
                "project_name": "Allocated Master Project",
            },
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201, response.content)
        project = Project.objects.get(pk=response.json()["project"]["id"])
        allocation = project.projectconsultantallocation_rows.get()
        self.assertEqual(allocation.consultant_id, self.consultant.id)
        self.assertEqual(allocation.serial_number, 77)
        self.assertEqual(allocation.attempt_number, 1)
        self.assertEqual(allocation.created_by_id, self.user.id)

    def test_project_master_creation_rolls_back_if_consultant_missing(self):
        ConsultantMaster.objects.all().delete()

        response = self.client.post(
            "/api/app/report-gen/project-master/create/",
            {
                "district": self.district.name_en,
                "project_name": "Unallocated Master Project",
            },
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 409, response.content)
        self.assertIn("No active Design Consultants", response.json()["error"])
        self.assertFalse(Project.objects.exists())

    def test_import_creation_allocates_once_and_reimport_does_not_duplicate(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Allocation Import"
        sheet.append(["District Name", "Name of Project"])
        sheet.append([self.district.name_en, "Allocated Imported Project"])
        sheet.append([self.district.name_en, "Second Allocated Imported Project"])

        with TemporaryDirectory() as temporary_folder:
            workbook_path = Path(temporary_folder) / "allocation-import.xlsx"
            workbook.save(workbook_path)
            parsed_rows = parse_district_wise(workbook_path)
            first_batch = create_import_batch(
                path=workbook_path,
                as_on_date=date(2026, 10, 5),
                user=self.user,
                parsed_rows=parsed_rows,
            )
            first_result = apply_import_batch(first_batch)
            second_batch = create_import_batch(
                path=workbook_path,
                as_on_date=date(2026, 10, 5),
                user=self.user,
                parsed_rows=parsed_rows,
            )
            second_result = apply_import_batch(second_batch)

        self.assertEqual(first_result["created"], 2)
        self.assertEqual(second_result["created"], 0)
        self.assertEqual(second_result["updated"], 2)
        allocations = list(
            ProjectConsultantAllocation.objects.order_by("id")
        )
        self.assertEqual(
            [allocation.serial_number for allocation in allocations],
            [77, 88],
        )
        self.assertEqual(
            allocations[0].consultant_id,
            self.consultant.id,
        )
        self.assertEqual(allocations[0].created_by_id, self.user.id)
        self.assertEqual(
            allocations[1].consultant_id,
            self.next_consultant.id,
        )

    def test_import_fails_and_rolls_back_when_consultants_are_unavailable(self):
        ConsultantMaster.objects.all().delete()
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Allocation Import"
        sheet.append(["District Name", "Name of Project"])
        sheet.append([self.district.name_en, "Unallocated Imported Project"])

        with TemporaryDirectory() as temporary_folder:
            workbook_path = Path(temporary_folder) / "allocation-import.xlsx"
            workbook.save(workbook_path)
            parsed_rows = parse_district_wise(workbook_path)
            batch = create_import_batch(
                path=workbook_path,
                as_on_date=date(2026, 10, 5),
                user=self.user,
                parsed_rows=parsed_rows,
            )

            with self.assertRaisesMessage(
                ConsultantAllocationError,
                "No active Design Consultants have a serial number",
            ):
                apply_import_batch(batch)

        batch.refresh_from_db()
        self.assertEqual(batch.status, ImportBatchStatus.FAILED)
        self.assertFalse(Project.objects.exists())


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class ConsultantAllocationDecisionApiTests(TestCase):
    def setUp(self):
        self.design_type, _ = ConsultantType.objects.get_or_create(
            name="Design Consultant",
            defaults={"is_active": True},
        )
        self.consultants = [
            ConsultantMaster.objects.create(
                name=f"Decision API Consultant {serial_number}",
                consultant_type=self.design_type,
                serial_number=serial_number,
            )
            for serial_number in (101, 102, 103)
        ]
        self.district = District.objects.create(name_en="Allocation Decision District")
        self.project = Project.objects.create(
            project_name="Allocation Decision API Project",
            natural_key="allocation-decision-api-project",
            district=self.district,
        )
        self.allocation = ProjectConsultantAllocation.objects.create(
            project=self.project,
            consultant=self.consultants[0],
            serial_number=101,
            attempt_number=1,
        )
        self.admin = User.objects.create_user(
            username="allocation-decision-admin",
            email="allocation-decision-admin@example.com",
            role=User.Role.ADMIN,
        )
        self.engineer = User.objects.create_user(
            username="allocation-decision-engineer",
            email="allocation-decision-engineer@example.com",
            role=User.Role.EDITOR,
        )
        self.engineer_access = UserAccess.objects.create(
            user=self.engineer,
            all_districts=False,
            can_view=True,
            can_add=True,
            can_edit=True,
        )
        self.engineer_access.districts.add(self.district)
        self.other_district = District.objects.create(
            name_en="Other Allocation Decision District"
        )
        self.reader = User.objects.create_user(
            username="allocation-decision-reader",
            email="allocation-decision-reader@example.com",
            role=User.Role.READER,
        )
        self.endpoint = (
            f"/api/app/report-gen/projects/{self.project.id}/"
            f"consultant-allocations/{self.allocation.id}/decision/"
        )
        self.history_endpoint = (
            f"/api/app/report-gen/projects/{self.project.id}/consultant-allocations/"
        )

    def test_history_endpoint_returns_attempts_and_decision_permission(self):
        self.client.force_login(self.engineer)

        response = self.client.get(self.history_endpoint)

        self.assertEqual(response.status_code, 200, response.content)
        result = response.json()
        self.assertTrue(result["can_decide"])
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["consultant_name"], self.consultants[0].name)
        self.assertEqual(result["items"][0]["status"], "PENDING")

    def test_denial_requires_trimmed_reason_and_reassigns_next_consultant(self):
        self.client.force_login(self.engineer)

        missing_reason = self.client.post(
            self.endpoint,
            {"decision": "DENIED", "denial_reason": "   "},
            content_type="application/json",
        )
        self.assertEqual(missing_reason.status_code, 400)
        self.allocation.refresh_from_db()
        self.assertEqual(self.allocation.status, ProjectConsultantAllocation.Status.PENDING)

        denied = self.client.post(
            self.endpoint,
            {
                "decision": "DENIED",
                "denial_reason": "  Project timeline is not suitable.  ",
            },
            content_type="application/json",
        )

        self.assertEqual(denied.status_code, 200, denied.content)
        result = denied.json()
        self.assertEqual(
            result["allocation"]["denial_reason"],
            "Project timeline is not suitable.",
        )
        self.assertEqual(result["allocation"]["status"], "DENIED")
        self.assertEqual(result["allocation"]["decided_by_id"], self.engineer.id)
        self.assertIsNotNone(result["allocation"]["decided_at"])
        self.assertEqual(result["reassignment"]["serial_number"], 102)
        self.assertEqual(
            result["reassignment"]["reassigned_from_id"],
            self.allocation.id,
        )
        self.assertEqual(result["reassignment"]["attempt_number"], 2)

    def test_acceptance_records_decision_without_reassignment(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            self.endpoint,
            {"decision": "ACCEPTED"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200, response.content)
        result = response.json()
        self.assertEqual(result["allocation"]["status"], "ACCEPTED")
        self.assertEqual(result["allocation"]["decided_by_id"], self.admin.id)
        self.assertIsNotNone(result["allocation"]["decided_at"])
        self.assertIsNone(result["reassignment"])
        self.assertEqual(ProjectConsultantAllocation.objects.count(), 1)

    def test_decided_allocation_cannot_be_decided_again(self):
        self.client.force_login(self.admin)
        accepted = self.client.post(
            self.endpoint,
            {"decision": "ACCEPTED"},
            content_type="application/json",
        )
        self.assertEqual(accepted.status_code, 200, accepted.content)

        repeated = self.client.post(
            self.endpoint,
            {"decision": "DENIED", "denial_reason": "Changed my mind."},
            content_type="application/json",
        )

        self.assertEqual(repeated.status_code, 409)
        self.assertEqual(ProjectConsultantAllocation.objects.count(), 1)

    def test_exhausted_consultants_keeps_denial_and_reports_no_reassignment(self):
        ConsultantMaster.objects.exclude(pk=self.consultants[0].pk).delete()
        self.client.force_login(self.admin)

        response = self.client.post(
            self.endpoint,
            {"decision": "DENIED", "denial_reason": "No capacity."},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200, response.content)
        result = response.json()
        self.assertEqual(result["allocation"]["status"], "DENIED")
        self.assertIsNone(result["reassignment"])
        self.assertIn("Every active Design Consultant", result["reassignment_error"])
        self.assertEqual(ProjectConsultantAllocation.objects.count(), 1)

    def test_reader_is_forbidden_and_engineer_without_district_access_is_forbidden(self):
        self.client.force_login(self.reader)
        reader_response = self.client.post(
            self.endpoint,
            {"decision": "ACCEPTED"},
            content_type="application/json",
        )
        self.assertEqual(reader_response.status_code, 403)
        reader_history = self.client.get(self.history_endpoint)
        self.assertEqual(reader_history.status_code, 200)
        self.assertFalse(reader_history.json()["can_decide"])

        self.engineer_access.districts.set([self.other_district])
        self.client.force_login(self.engineer)
        outside_scope_history = self.client.get(self.history_endpoint)
        self.assertEqual(outside_scope_history.status_code, 403)
        outside_scope_response = self.client.post(
            self.endpoint,
            {"decision": "ACCEPTED"},
            content_type="application/json",
        )
        self.assertEqual(outside_scope_response.status_code, 403)
        self.allocation.refresh_from_db()
        self.assertEqual(self.allocation.status, ProjectConsultantAllocation.Status.PENDING)
