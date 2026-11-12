from authentication.models import User
from django.test import TestCase, override_settings

NO_TOOLBAR = override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)


class PresetSharingMixin:
    """My / Global / All-users rules, shared by Excel and PPT saved reports."""

    endpoint = ""
    payload = {}

    def setUp(self):
        self.owner = User.objects.create_user(
            username="preset-owner", email="owner@example.com", password="pass12345"
        )
        self.other = User.objects.create_user(
            username="preset-other", email="other@example.com", password="pass12345"
        )
        self.admin = User.objects.create_user(
            username="preset-admin",
            email="admin@example.com",
            password="pass12345",
            role=User.Role.ADMIN,
        )
        self.client.force_login(self.owner)
        response = self.client.post(
            self.endpoint, self.payload, content_type="application/json"
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.item = response.json()["item"]

    def post(self, path, data=None):
        return self.client.post(
            f"{self.endpoint}{self.item['id']}/{path}",
            data or {},
            content_type="application/json",
        )

    def share(self, is_global):
        return self.post("share/", {"is_global": is_global})

    def listed(self):
        return self.client.get(self.endpoint).json()

    def test_new_report_is_private_and_owned(self):
        self.assertFalse(self.item["is_global"])
        self.assertTrue(self.item["is_mine"])
        self.assertTrue(self.item["can_manage"])
        self.assertEqual(self.item["owner_id"], self.owner.id)

    def test_private_report_is_hidden_from_other_users(self):
        self.client.force_login(self.other)
        self.assertEqual(self.listed()["items"], [])
        self.assertEqual(self.share(True).status_code, 404)
        self.assertEqual(self.post("delete/").status_code, 404)

    def test_global_report_is_visible_but_read_only_for_others(self):
        shared = self.share(True)
        self.assertEqual(shared.status_code, 200)
        self.assertTrue(shared.json()["item"]["is_global"])

        self.client.force_login(self.other)
        data = self.listed()
        self.assertFalse(data["is_admin"])
        self.assertEqual(len(data["items"]), 1)
        row = data["items"][0]
        self.assertTrue(row["is_global"])
        self.assertFalse(row["is_mine"])
        self.assertFalse(row["can_manage"])
        self.assertEqual(self.post("", self.payload).status_code, 403)
        self.assertEqual(self.share(False).status_code, 403)
        self.assertEqual(self.post("delete/").status_code, 403)

    def test_owner_can_make_report_private_again(self):
        self.share(True)
        self.assertFalse(self.share(False).json()["item"]["is_global"])
        self.client.force_login(self.other)
        self.assertEqual(self.listed()["items"], [])

    def test_admin_sees_and_manages_private_reports(self):
        self.client.force_login(self.admin)
        data = self.listed()
        self.assertTrue(data["is_admin"])
        self.assertEqual(len(data["items"]), 1)
        row = data["items"][0]
        self.assertFalse(row["is_mine"])
        self.assertTrue(row["can_manage"])
        self.assertEqual(self.share(True).status_code, 200)
        self.assertEqual(self.post("delete/").status_code, 200)

    # --- Copy to My Reports / one copy per report in Global ---

    def create(self, **changes):
        response = self.client.post(
            self.endpoint, {**self.payload, **changes}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()["item"]

    def item_post(self, item, path, data=None):
        return self.client.post(
            f"{self.endpoint}{item['id']}/{path}",
            data or {},
            content_type="application/json",
        )

    def test_any_user_can_copy_global_report_to_my_reports(self):
        self.share(True)
        for user in (self.other, self.admin):
            self.client.force_login(user)
            response = self.post("copy/")
            self.assertEqual(response.status_code, 201, response.content)
            copy = response.json()["item"]
            self.assertEqual(copy["title"], f"{self.payload['title']} (copy)")
            self.assertTrue(copy["is_mine"])
            self.assertFalse(copy["is_global"])
            self.assertEqual(copy["owner_id"], user.id)

    def test_copy_keeps_original_in_global(self):
        self.share(True)
        self.client.force_login(self.other)
        self.post("copy/")
        rows = {row["id"]: row for row in self.listed()["items"]}
        self.assertEqual(len(rows), 2)
        original = rows[self.item["id"]]
        self.assertTrue(original["is_global"])
        self.assertTrue(original["in_my_reports"])
        self.client.force_login(self.owner)
        self.assertEqual(len(self.listed()["items"]), 1)

    def test_same_report_is_copied_only_once(self):
        self.share(True)
        self.client.force_login(self.other)
        self.assertFalse(self.listed()["items"][0]["in_my_reports"])
        self.assertEqual(self.post("copy/").status_code, 201)
        again = self.post("copy/")
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.json()["error"], "This report is already in your My Reports.")

    def test_owner_and_private_reports_cannot_be_copied(self):
        self.share(True)
        self.assertEqual(self.post("copy/").status_code, 409)
        self.share(False)
        self.client.force_login(self.admin)
        self.assertEqual(self.post("copy/").status_code, 400)
        self.client.force_login(self.other)
        self.assertEqual(self.post("copy/").status_code, 404)

    def test_copy_cannot_be_made_global_again(self):
        self.share(True)
        self.client.force_login(self.other)
        copy = self.post("copy/").json()["item"]
        response = self.item_post(copy, "share/", {"is_global": True})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"], "This report is already in Global Reports.")

    def test_same_report_from_another_user_cannot_go_global(self):
        self.share(True)
        self.client.force_login(self.other)
        same = self.create(title="Different name")
        response = self.item_post(same, "share/", {"is_global": True})
        self.assertEqual(response.status_code, 409)
        different = self.create(title="Other report", **self.changed)
        self.assertEqual(
            self.item_post(different, "share/", {"is_global": True}).status_code, 200
        )

    def test_global_report_cannot_be_edited_into_a_duplicate(self):
        self.share(True)
        self.client.force_login(self.other)
        mine = self.create(title="Mine", **self.changed)
        self.item_post(mine, "share/", {"is_global": True})
        response = self.item_post(mine, "", {**self.payload, "title": "Mine"})
        self.assertEqual(response.status_code, 409)
        # Renaming alone is always allowed, even for existing duplicates.
        renamed = self.item_post(mine, "", {**self.payload, **self.changed, "title": "New"})
        self.assertEqual(renamed.status_code, 200)


@NO_TOOLBAR
class InteractivePresetSharingTests(PresetSharingMixin, TestCase):
    endpoint = "/api/app/report-gen/interactive/presets/"
    payload = {"title": "District sheets", "sheet_by": "", "columns": ["district"]}
    changed = {"columns": ["district", "aa_amount"]}

    def test_list_includes_filter_and_column_details(self):
        row = self.listed()["items"][0]
        self.assertEqual([col["key"] for col in row["column_items"]], ["district"])
        self.assertIn("filter_items", row)


@NO_TOOLBAR
class PresentationPresetSharingTests(PresetSharingMixin, TestCase):
    endpoint = "/api/app/report-gen/presentations/presets/"
    payload = {"title": "Monthly deck", "template": "custom_deck"}
    changed = {"template": "scheme_abstract"}

    def test_list_includes_filter_items_for_compare(self):
        row = self.listed()["items"][0]
        self.assertEqual(row["filter_items"], [])
        self.assertIn("settings", row)


@NO_TOOLBAR
class PrivatePresetVisibilityTests(TestCase):
    """Private Excel reports must not leak through the layout and PPT endpoints."""

    NOT_FOUND = [["Saved Interactive report not found."]]
    # The report's own columns, as the review design labels them.
    OWN_HEADERS = ["Sl. NO", "District Name", "Amount of A.A (Rs. in Cr)"]

    def setUp(self):
        make = User.objects.create_user
        self.owner = make(username="vis-owner", email="vo@example.com", password="pass12345")
        self.other = make(username="vis-other", email="vx@example.com", password="pass12345")
        self.admin = make(
            username="vis-admin",
            email="va@example.com",
            password="pass12345",
            role=User.Role.ADMIN,
        )
        self.su = make(
            username="vis-su",
            email="vs@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.private = self.make_preset("Private one", created_by=self.owner)
        self.shared = self.make_preset("Shared one", created_by=self.owner, is_global=True)
        self.orphan = self.make_preset("Orphan private", created_by=None)
        self.orphan_global = self.make_preset("Orphan global", created_by=None, is_global=True)

    @staticmethod
    def make_preset(title, **kwargs):
        from report_gen.models import InteractivePreset

        return InteractivePreset.objects.create(
            title=title, columns=["district", "aa_amount"], **kwargs
        )

    @staticmethod
    def code(preset):
        return f"interactive-preset-{preset.id}"

    @staticmethod
    def deck_body(preset_id):
        return {
            "template": "custom_deck",
            "title": "Deck",
            "settings": {
                "design_template": "bmsicl_review",
                "slides": [
                    {
                        "layout": "full_table",
                        "title": "S",
                        "sources": [{"type": "interactive_preset", "preset_id": preset_id}],
                    }
                ]
            },
        }

    def layout_codes(self, user):
        self.client.force_login(user)
        response = self.client.get("/api/app/report-gen/column-layouts/")
        self.assertEqual(response.status_code, 200)
        return [item["code"] for item in response.json()["items"]]

    def meta_ids(self, user):
        self.client.force_login(user)
        response = self.client.get("/api/app/report-gen/presentations/")
        self.assertEqual(response.status_code, 200)
        return [item["id"] for item in response.json()["interactive_presets"]]

    def preview_slide(self, user, preset_id):
        self.client.force_login(user)
        response = self.client.post(
            "/api/app/report-gen/presentations/preview/",
            self.deck_body(preset_id),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        return next(s for s in response.json()["slides"] if s.get("title") == "S")

    def test_owner_sees_private_report_everywhere(self):
        self.assertIn(self.code(self.private), self.layout_codes(self.owner))
        self.assertIn(self.private.id, self.meta_ids(self.owner))
        slide = self.preview_slide(self.owner, self.private.id)
        self.assertEqual(slide["headers"], self.OWN_HEADERS)

    def test_other_user_cannot_list_private_report_in_layouts(self):
        codes = self.layout_codes(self.other)
        self.assertNotIn(self.code(self.private), codes)
        self.assertNotIn(self.code(self.orphan), codes)

    def test_other_user_gets_same_404_for_private_and_missing_layout(self):
        self.client.force_login(self.other)
        hidden = self.client.get(f"/api/app/report-gen/column-layouts/{self.code(self.private)}/")
        missing = self.client.get("/api/app/report-gen/column-layouts/interactive-preset-999999/")
        self.assertEqual(hidden.status_code, 404)
        self.assertEqual(hidden.content, missing.content)

    def test_other_user_cannot_list_private_report_in_presentation_meta(self):
        ids = self.meta_ids(self.other)
        self.assertNotIn(self.private.id, ids)
        self.assertNotIn(self.orphan.id, ids)

    def test_other_user_preview_of_private_preset_looks_like_missing(self):
        hidden = self.preview_slide(self.other, self.private.id)
        missing = self.preview_slide(self.other, 999999)
        self.assertEqual(hidden["rows"], self.NOT_FOUND)
        self.assertEqual(hidden["headers"], missing["headers"])
        self.assertEqual(hidden["rows"], missing["rows"])

    def test_other_user_export_does_not_use_private_preset(self):
        from io import BytesIO
        from zipfile import ZipFile

        self.client.force_login(self.other)
        response = self.client.post(
            "/api/app/report-gen/presentations/export/",
            self.deck_body(self.private.id),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        with ZipFile(BytesIO(response.content)) as deck:
            text = "".join(
                deck.read(name).decode("utf8", "ignore")
                for name in deck.namelist()
                if name.startswith("ppt/slides/slide")
            )
        self.assertIn("Saved Interactive report not found.", text)
        self.assertNotIn("A. A Amount", text)

    def test_review_design_is_the_default_and_inauguration_is_offered(self):
        self.client.force_login(self.owner)
        meta = self.client.get("/api/app/report-gen/presentations/").json()
        keys = [item["key"] for item in meta["design_templates"]]
        self.assertEqual(keys, ["bmsicl_review", "inauguration_photos"])
        self.assertEqual(meta["defaults"]["settings"]["design_template"], "bmsicl_review")

    def test_global_report_stays_visible_to_other_users(self):
        codes = self.layout_codes(self.other)
        self.assertIn(self.code(self.shared), codes)
        self.assertIn(self.code(self.orphan_global), codes)
        self.assertIn(self.shared.id, self.meta_ids(self.other))
        self.assertEqual(self.preview_slide(self.other, self.shared.id)["headers"], self.OWN_HEADERS)

    def test_making_report_private_again_hides_it(self):
        self.shared.is_global = False
        self.shared.save()
        self.assertNotIn(self.code(self.shared), self.layout_codes(self.other))
        self.assertNotIn(self.shared.id, self.meta_ids(self.other))
        self.assertEqual(self.preview_slide(self.other, self.shared.id)["rows"], self.NOT_FOUND)

    def test_admin_and_super_user_keep_access_to_private_reports(self):
        for user in (self.admin, self.su):
            with self.subTest(role=user.role):
                codes = self.layout_codes(user)
                self.assertIn(self.code(self.private), codes)
                self.assertIn(self.code(self.orphan), codes)
                ids = self.meta_ids(user)
                self.assertIn(self.private.id, ids)
                self.assertIn(self.orphan.id, ids)
                self.assertNotEqual(self.preview_slide(user, self.private.id)["rows"], self.NOT_FOUND)

    def test_built_in_layouts_are_unaffected_for_normal_users(self):
        codes = self.layout_codes(self.other)
        for builtin in ("project-master", "interactive", "ABS"):
            self.assertIn(builtin, codes)

    def test_null_owner_private_report_is_admin_only(self):
        from report_gen.preset_sharing import can_manage_preset

        self.assertFalse(can_manage_preset(self.other, self.orphan))
        self.assertTrue(can_manage_preset(self.admin, self.orphan))
