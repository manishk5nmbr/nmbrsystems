from authentication.models import User
from django.test import TestCase, override_settings
from report_gen.models import ConsultantType


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class ConsultantSerialNumberApiTests(TestCase):
    def setUp(self):
        self.design, _ = ConsultantType.objects.get_or_create(name="Design Consultant")
        self.supervision, _ = ConsultantType.objects.get_or_create(
            name="Supervision Consultant"
        )
        self.user = User.objects.create_user(
            username="consultant-serial-api-test",
            email="consultant-serial-api-test@example.com",
            password="pass12345",
            role=User.Role.ADMIN,
        )
        self.client.force_login(self.user)
        self.endpoint = "/api/app/report-gen/names/consultants/"

    def create_consultant(self, name, consultant_type, serial_number=None):
        payload = {
            "name": name,
            "consultant_type_id": consultant_type.id,
        }
        if serial_number is not None:
            payload["serial_number"] = serial_number
        return self.client.post(
            self.endpoint,
            payload,
            content_type="application/json",
        )

    def test_design_consultant_requires_positive_integer_serial(self):
        for name, serial_number in (
            ("Missing serial", None),
            ("Zero serial", 0),
            ("Negative serial", -1),
            ("Text serial", "not-a-number"),
        ):
            with self.subTest(serial_number=serial_number):
                response = self.create_consultant(name, self.design, serial_number)
                self.assertEqual(response.status_code, 400, response.content)

    def test_valid_serial_is_returned_by_api(self):
        response = self.create_consultant("Design One", self.design, 1)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["item"]["serial_number"], 1)

    def test_serial_must_be_unique_within_consultant_type_on_create_and_update(self):
        first = self.create_consultant("Design One", self.design, 1)
        self.assertEqual(first.status_code, 201, first.content)

        duplicate_create = self.create_consultant("Design Duplicate", self.design, 1)
        self.assertEqual(duplicate_create.status_code, 409, duplicate_create.content)

        second = self.create_consultant("Design Two", self.design, 2)
        self.assertEqual(second.status_code, 201, second.content)
        duplicate_update = self.client.post(
            f"{self.endpoint}{second.json()['item']['id']}/",
            {
                "name": "Design Two",
                "consultant_type_id": self.design.id,
                "serial_number": 1,
            },
            content_type="application/json",
        )
        self.assertEqual(duplicate_update.status_code, 409, duplicate_update.content)

    def test_serial_number_is_scoped_to_consultant_type(self):
        design = self.create_consultant("Design One", self.design, 1)
        supervision = self.create_consultant("Supervision One", self.supervision, 1)
        self.assertEqual(design.status_code, 201, design.content)
        self.assertEqual(supervision.status_code, 201, supervision.content)

    def test_non_design_consultant_does_not_require_serial(self):
        response = self.create_consultant(
            "Supervision Without Serial", self.supervision
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertIsNone(response.json()["item"]["serial_number"])
