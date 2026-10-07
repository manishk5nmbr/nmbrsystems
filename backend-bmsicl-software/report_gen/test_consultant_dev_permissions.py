from django.test import TestCase, override_settings

from authentication.models import User
from report_gen.models import ConsultantType


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class LocalEngineerConsultantPermissionTests(TestCase):
    def setUp(self):
        self.engineer = User.objects.create_user(
            username="local-consultant-engineer",
            email="local-consultant-engineer@example.com",
            password="test-password",
            role=User.Role.EDITOR,
        )
        self.design_type, _ = ConsultantType.objects.get_or_create(
            name="Design Consultant"
        )
        self.client.force_login(self.engineer)
        self.collection_url = "/api/app/report-gen/names/consultants/"

    @override_settings(DEBUG=True)
    def test_local_engineer_can_create_and_update_consultants_only(self):
        listed = self.client.get(self.collection_url, HTTP_HOST="localhost:3001")
        self.assertEqual(listed.status_code, 200)
        self.assertTrue(listed.json()["can_manage"])

        created = self.client.post(
            self.collection_url,
            {
                "name": "Local Engineer Test Designer",
                "consultant_type_id": self.design_type.id,
                "serial_number": 901,
            },
            content_type="application/json",
            HTTP_HOST="localhost:3001",
        )
        self.assertEqual(created.status_code, 201, created.content)
        consultant_id = created.json()["item"]["id"]

        updated = self.client.post(
            f"{self.collection_url}{consultant_id}/",
            {
                "name": "Local Engineer Test Designer Updated",
                "consultant_type_id": self.design_type.id,
                "serial_number": 901,
            },
            content_type="application/json",
            HTTP_HOST="localhost:3001",
        )
        self.assertEqual(updated.status_code, 200, updated.content)

        deleted = self.client.post(
            f"{self.collection_url}{consultant_id}/delete/",
            HTTP_HOST="localhost:3001",
        )
        self.assertEqual(deleted.status_code, 403)

        other_master = self.client.post(
            "/api/app/report-gen/names/schemes/",
            {"name": "Engineer Test Scheme", "code": "ENGINEER-TEST"},
            content_type="application/json",
            HTTP_HOST="localhost:3001",
        )
        self.assertEqual(other_master.status_code, 403)

    @override_settings(
        DEBUG=True,
        ALLOWED_HOSTS=["localhost", "127.0.0.1", "reports.example.test"],
    )
    def test_debug_engineer_is_denied_from_non_local_host(self):
        listed = self.client.get(
            self.collection_url, HTTP_HOST="reports.example.test"
        )
        self.assertEqual(listed.status_code, 200)
        self.assertFalse(listed.json()["can_manage"])

        created = self.client.post(
            self.collection_url,
            {
                "name": "Remote Engineer Test Designer",
                "consultant_type_id": self.design_type.id,
                "serial_number": 902,
            },
            content_type="application/json",
            HTTP_HOST="reports.example.test",
        )
        self.assertEqual(created.status_code, 403)

    @override_settings(DEBUG=False)
    def test_engineer_is_denied_when_debug_is_disabled(self):
        listed = self.client.get(self.collection_url, HTTP_HOST="localhost:3001")
        self.assertEqual(listed.status_code, 200)
        self.assertFalse(listed.json()["can_manage"])

        created = self.client.post(
            self.collection_url,
            {
                "name": "Production Engineer Test Designer",
                "consultant_type_id": self.design_type.id,
                "serial_number": 903,
            },
            content_type="application/json",
            HTTP_HOST="localhost:3001",
        )
        self.assertEqual(created.status_code, 403)
