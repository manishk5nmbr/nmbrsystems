from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from authentication.models import User
from report_gen.models import (
    ConsultantMaster,
    ConsultantType,
    Project,
    ProjectConsultantAllocation,
)


class ProjectConsultantAllocationModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="allocation-history-test",
            email="allocation-history-test@example.com",
            password="test-password",
        )
        self.design_type = ConsultantType.objects.create(name="Allocation Test Design")
        self.first_consultant = ConsultantMaster.objects.create(
            name="Allocation Test Consultant One",
            consultant_type=self.design_type,
            serial_number=901,
        )
        self.second_consultant = ConsultantMaster.objects.create(
            name="Allocation Test Consultant Two",
            consultant_type=self.design_type,
            serial_number=902,
        )
        self.project = Project.objects.create(
            project_name="Allocation History Test Project",
            natural_key="allocation-history-test-project",
        )

    def test_pending_and_denied_attempts_preserve_history_and_reassignment(self):
        first = ProjectConsultantAllocation.objects.create(
            project=self.project,
            consultant=self.first_consultant,
            serial_number=901,
            attempt_number=1,
            created_by=self.user,
        )
        decided_at = timezone.now()
        first.status = ProjectConsultantAllocation.Status.DENIED
        first.denial_reason = "Consultant unavailable for this project."
        first.decided_at = decided_at
        first.decided_by = self.user
        first.save()

        second = ProjectConsultantAllocation.objects.create(
            project=self.project,
            consultant=self.second_consultant,
            serial_number=902,
            attempt_number=2,
            reassigned_from=first,
            created_by=self.user,
        )

        attempts = list(
            ProjectConsultantAllocation.objects.filter(project=self.project)
        )
        self.assertEqual(attempts, [first, second])
        self.assertEqual(attempts[0].status, ProjectConsultantAllocation.Status.DENIED)
        self.assertEqual(
            attempts[0].denial_reason,
            "Consultant unavailable for this project.",
        )
        self.assertEqual(attempts[0].decided_by_id, self.user.id)
        self.assertEqual(attempts[0].decided_at, decided_at)
        self.assertEqual(attempts[1].status, ProjectConsultantAllocation.Status.PENDING)
        self.assertEqual(attempts[1].serial_number, 902)
        self.assertEqual(attempts[1].reassigned_from_id, first.id)

    def test_attempt_number_must_be_unique_within_project(self):
        ProjectConsultantAllocation.objects.create(
            project=self.project,
            consultant=self.first_consultant,
            serial_number=901,
            attempt_number=1,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProjectConsultantAllocation.objects.create(
                project=self.project,
                consultant=self.second_consultant,
                serial_number=902,
                attempt_number=1,
            )

    def test_denied_attempt_requires_a_non_empty_reason(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProjectConsultantAllocation.objects.create(
                project=self.project,
                consultant=self.first_consultant,
                serial_number=901,
                attempt_number=1,
                status=ProjectConsultantAllocation.Status.DENIED,
            )

    def test_decision_timestamp_is_optional_until_decided(self):
        attempt = ProjectConsultantAllocation.objects.create(
            project=self.project,
            consultant=self.first_consultant,
            serial_number=901,
            attempt_number=1,
        )
        self.assertIsNone(attempt.decided_at)
        self.assertIsNone(attempt.decided_by_id)
        self.assertLess(timezone.now() - attempt.assigned_at, timedelta(minutes=1))
