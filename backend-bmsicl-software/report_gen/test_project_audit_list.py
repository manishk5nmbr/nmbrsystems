"""Activity Log list endpoint: sorting (incl. id) and pagination."""

from datetime import datetime, timedelta, timezone as dt_tz

from django.test import TestCase, override_settings

from authentication.models import User
from report_gen.project_audit import ProjectAudit

URL = "/api/app/report-gen/project-audits/"

NO_TOOLBAR = override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)


@NO_TOOLBAR
class ProjectAuditListTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            username="admin1", email="admin1@example.com", password="pass12345",
            role=User.Role.ADMIN,
        )
        base = datetime(2026, 11, 1, 10, 0, tzinfo=dt_tz.utc)
        # updated_on runs OPPOSITE to id, so sorting by id and by updated_on
        # give different results and a silent fallback would be caught.
        actions = ["update", "create", "delete", "update", "create"]
        cls.rows = [
            ProjectAudit.objects.create(
                label="Project", project_id=1, action=action, columns=f"col{i}",
                updated_by=cls.admin,
                updated_on=base - timedelta(hours=i),
            )
            for i, action in enumerate(actions)
        ]
        cls.ids = [r.id for r in cls.rows]  # ascending ids

    def setUp(self):
        self.client.force_login(self.admin)

    def _ids(self, **params):
        response = self.client.get(URL, params)
        self.assertEqual(response.status_code, 200)
        return [item["id"] for item in response.json()["items"]], response.json()

    def test_default_is_newest_updated_on_first(self):
        ids, _ = self._ids()
        # updated_on is largest for the first-created row.
        self.assertEqual(ids, self.ids)

    def test_updated_on_ascending_and_descending(self):
        asc, _ = self._ids(sort_by="updated_on", sort_order="asc")
        desc, _ = self._ids(sort_by="updated_on", sort_order="desc")
        self.assertEqual(asc, list(reversed(self.ids)))
        self.assertEqual(desc, self.ids)

    def test_id_ascending(self):
        ids, _ = self._ids(sort_by="id", sort_order="asc")
        self.assertEqual(ids, self.ids)

    def test_id_descending(self):
        ids, _ = self._ids(sort_by="id", sort_order="desc")
        self.assertEqual(ids, list(reversed(self.ids)))

    def test_action_sort_uses_id_as_tiebreaker(self):
        asc, _ = self._ids(sort_by="action", sort_order="asc")
        # create (ids[1], ids[4]), delete (ids[2]), update (ids[0], ids[3])
        self.assertEqual(
            asc,
            [self.ids[1], self.ids[4], self.ids[2], self.ids[0], self.ids[3]],
        )

    def test_unknown_sort_field_falls_back_to_updated_on(self):
        ids, _ = self._ids(sort_by="nonsense", sort_order="desc")
        self.assertEqual(ids, self.ids)

    def test_pagination_page_one_and_two(self):
        page1, body1 = self._ids(sort_by="id", sort_order="asc", limit=2, page=1)
        page2, body2 = self._ids(sort_by="id", sort_order="asc", limit=2, page=2)
        page3, _ = self._ids(sort_by="id", sort_order="asc", limit=2, page=3)
        self.assertEqual(page1, self.ids[0:2])
        self.assertEqual(page2, self.ids[2:4])
        self.assertEqual(page3, self.ids[4:5])
        self.assertEqual(body1["page"], 1)
        self.assertEqual(body2["page"], 2)
        self.assertEqual(body2["count"], 5)
        self.assertEqual(body2["total_pages"], 3)
        self.assertTrue(body1["has_next"] and not body1["has_previous"])
        self.assertTrue(body2["has_next"] and body2["has_previous"])

    def test_pages_do_not_overlap_with_id_sort_descending(self):
        page1, _ = self._ids(sort_by="id", sort_order="desc", limit=3, page=1)
        page2, _ = self._ids(sort_by="id", sort_order="desc", limit=3, page=2)
        self.assertEqual(page1 + page2, list(reversed(self.ids)))

    def test_bad_page_and_out_of_range_page_are_clamped(self):
        _, body = self._ids(page="abc", limit=2)
        self.assertEqual(body["page"], 1)
        _, body = self._ids(page=99, limit=2)
        self.assertEqual(body["page"], 3)  # last page, reported back to the caller

    def test_date_is_shown_in_local_time(self):
        ProjectAudit.objects.all().delete()
        ProjectAudit.objects.create(
            label="Project", project_id=1, action="update", columns="c",
            updated_by=self.admin,
            updated_on=datetime(2026, 11, 1, 20, 0, 5, tzinfo=dt_tz.utc),
        )
        _, body = self._ids()
        # 20:00:05 UTC is 01:30:05 the next day in Asia/Kolkata.
        self.assertEqual(body["items"][0]["updated_on"], "02-11-2026 01:30:05")
