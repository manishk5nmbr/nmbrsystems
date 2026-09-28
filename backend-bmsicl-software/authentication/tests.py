from django.test import TestCase, override_settings

from authentication.models import User


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class SuperUserRoleTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="team-admin",
            email="team-admin@example.com",
            password="pass12345",
            role=User.Role.ADMIN,
        )
        self.su = User.objects.create_user(
            username="team-su",
            email="team-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )
        self.other_su = User.objects.create_user(
            username="other-su",
            email="other-su@example.com",
            password="pass12345",
            role=User.Role.SU,
        )

    def test_admin_cannot_assign_or_change_su(self):
        self.client.force_login(self.admin)
        create = self.client.post(
            "/api/oauth/team/create/",
            data={
                "email": "new-su@example.com",
                "password": "pass12345",
                "role": "SU",
                "can_access_reports": True,
            },
            content_type="application/json",
        )
        self.assertEqual(create.status_code, 403)

        update = self.client.post(
            f"/api/oauth/team/{self.other_su.id}/update/",
            data={"role": "EDITOR"},
            content_type="application/json",
        )
        self.assertEqual(update.status_code, 403)

        reuse = self.client.post(
            "/api/oauth/team/create/",
            data={
                "email": self.other_su.email,
                "role": "EDITOR",
                "can_access_reports": True,
            },
            content_type="application/json",
        )
        self.assertEqual(reuse.status_code, 403)

    def test_su_can_assign_su(self):
        self.client.force_login(self.su)
        response = self.client.post(
            "/api/oauth/team/create/",
            data={
                "email": "promoted@example.com",
                "password": "pass12345",
                "role": "SU",
                "can_access_reports": True,
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["user"]["role"], "SU")


@override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)
class AccessControlTests(TestCase):
    def setUp(self):
        from report_gen.models import District, Project

        self.patna = District.objects.create(name_en="Patna")
        self.gaya = District.objects.create(name_en="Gaya")
        Project.objects.create(
            project_name="Patna HWC",
            natural_key="nk-patna",
            district=self.patna,
        )
        Project.objects.create(
            project_name="Gaya HWC",
            natural_key="nk-gaya",
            district=self.gaya,
        )
        self.admin = User.objects.create_user(
            username="access-admin",
            email="access-admin@example.com",
            password="pass12345",
            role=User.Role.ADMIN,
        )
        self.editor = User.objects.create_user(
            username="access-editor",
            email="access-editor@example.com",
            password="pass12345",
            role=User.Role.EDITOR,
        )

    def test_admin_can_assign_district_and_editor_is_scoped(self):
        self.client.force_login(self.admin)
        catalog = self.client.get("/api/oauth/access/")
        self.assertEqual(catalog.status_code, 200)
        saved = self.client.post(
            f"/api/oauth/access/{self.editor.id}/",
            data={
                "district_ids": [self.patna.id],
                "modules": ["dashboard", "projects"],
                "can_add": True,
                "can_edit": True,
                "can_delete": False,
            },
            content_type="application/json",
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["user"]["access"]["assigned_district_ids"], [self.patna.id])

        self.client.force_login(self.editor)
        all_allowed = self.client.get("/api/app/report-gen/projects/")
        self.assertEqual(all_allowed.status_code, 200)
        names = [row["project_name"] for row in all_allowed.json()["projects"]]
        self.assertEqual(names, ["Patna HWC"])

        other = self.client.get(f"/api/app/report-gen/projects/?scope_district={self.gaya.id}")
        self.assertEqual(other.json()["count"], 0)

    def test_unassigned_editor_uses_default_all_district_scope(self):
        self.client.force_login(self.editor)
        response = self.client.get("/api/app/report-gen/project-master/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 2)

    def test_editor_cannot_open_access_catalog(self):
        self.client.force_login(self.editor)
        response = self.client.get("/api/oauth/access/")
        self.assertEqual(response.status_code, 403)

    def test_view_and_edit_window_are_saved(self):
        self.client.force_login(self.admin)
        saved = self.client.post(
            f"/api/oauth/access/{self.editor.id}/",
            data={
                "district_ids": [self.patna.id],
                "modules": ["projects"],
                "can_view": True,
                "can_add": True,
                "can_edit": True,
                "can_delete": True,
                "edit_always": False,
                "edit_days": 5,
                "delete_always": True,
            },
            content_type="application/json",
        )
        self.assertEqual(saved.status_code, 200)
        access = saved.json()["user"]["access"]
        self.assertTrue(access["can_view"])
        self.assertFalse(access["edit_always"])
        self.assertEqual(access["edit_days"], 5)
        self.assertTrue(access["delete_always"])
        self.assertIsNone(access["delete_days"])

    def test_editor_without_view_sees_no_projects(self):
        self.client.force_login(self.admin)
        self.client.post(
            f"/api/oauth/access/{self.editor.id}/",
            data={
                "district_ids": [self.patna.id],
                "modules": ["projects"],
                "can_view": False,
                "can_add": True,
            },
            content_type="application/json",
        )
        self.client.force_login(self.editor)
        response = self.client.get("/api/app/report-gen/projects/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["projects"], [])

    def test_editor_can_only_change_own_records_within_window(self):
        from datetime import timedelta

        from django.utils import timezone
        from report_gen.models import Project, ProjectProgression

        project = Project.objects.get(natural_key="nk-patna")
        self.client.force_login(self.admin)
        self.client.post(
            f"/api/oauth/access/{self.editor.id}/",
            data={
                "district_ids": [self.patna.id],
                "modules": ["projects"],
                "can_view": True,
                "can_edit": True,
                "can_delete": True,
                "edit_always": False,
                "edit_days": 2,
                "delete_always": False,
                "delete_days": 2,
            },
            content_type="application/json",
        )
        own = ProjectProgression.objects.create(
            project=project,
            report_date=timezone.localdate(),
            created_by=self.editor,
        )
        other = ProjectProgression.objects.create(
            project=project,
            report_date=timezone.localdate() - timedelta(days=1),
            created_by=self.admin,
        )
        expired = ProjectProgression.objects.create(
            project=project,
            report_date=timezone.localdate() - timedelta(days=2),
            created_by=self.editor,
        )
        ProjectProgression.objects.filter(pk=expired.pk).update(
            created_date=timezone.now() - timedelta(days=10)
        )

        self.client.force_login(self.editor)
        own_ok = self.client.post(
            f"/api/app/report-gen/projects/{project.id}/progressions/{own.id}/",
            data={"comments": "mine"},
            content_type="application/json",
        )
        self.assertEqual(own_ok.status_code, 200)

        other_denied = self.client.post(
            f"/api/app/report-gen/projects/{project.id}/progressions/{other.id}/",
            data={"comments": "not mine"},
            content_type="application/json",
        )
        self.assertEqual(other_denied.status_code, 403)

        expired_denied = self.client.post(
            f"/api/app/report-gen/projects/{project.id}/progressions/{expired.id}/",
            data={"comments": "too old"},
            content_type="application/json",
        )
        self.assertEqual(expired_denied.status_code, 403)

    def test_zero_and_never_windows_are_saved(self):
        self.client.force_login(self.admin)
        saved = self.client.post(
            f"/api/oauth/access/{self.editor.id}/",
            data={
                "district_ids": [self.patna.id],
                "modules": ["projects"],
                "can_view": True,
                "can_edit": True,
                "can_delete": True,
                "edit_always": False,
                "edit_days": 0,
                "delete_always": False,
                "delete_days": -1,
            },
            content_type="application/json",
        )
        self.assertEqual(saved.status_code, 200)
        access = saved.json()["user"]["access"]
        self.assertFalse(access["edit_always"])
        self.assertEqual(access["edit_days"], 0)
        self.assertFalse(access["delete_always"])
        self.assertEqual(access["delete_days"], -1)

    def test_zero_means_same_calendar_day(self):
        from datetime import timedelta

        from django.utils import timezone
        from report_gen.models import Project, ProjectProgression

        project = Project.objects.get(natural_key="nk-patna")
        self.client.force_login(self.admin)
        self.client.post(
            f"/api/oauth/access/{self.editor.id}/",
            data={
                "district_ids": [self.patna.id],
                "modules": ["projects"],
                "can_view": True,
                "can_edit": True,
                "edit_always": False,
                "edit_days": 0,
            },
            content_type="application/json",
        )
        same_day = ProjectProgression.objects.create(
            project=project,
            report_date=timezone.localdate(),
            created_by=self.editor,
        )
        previous_day = ProjectProgression.objects.create(
            project=project,
            report_date=timezone.localdate() - timedelta(days=1),
            created_by=self.editor,
        )
        ProjectProgression.objects.filter(pk=previous_day.pk).update(
            created_date=timezone.now() - timedelta(days=1)
        )

        self.client.force_login(self.editor)
        same_ok = self.client.post(
            f"/api/app/report-gen/projects/{project.id}/progressions/{same_day.id}/",
            data={"comments": "today"},
            content_type="application/json",
        )
        self.assertEqual(same_ok.status_code, 200)

        previous_denied = self.client.post(
            f"/api/app/report-gen/projects/{project.id}/progressions/{previous_day.id}/",
            data={"comments": "yesterday"},
            content_type="application/json",
        )
        self.assertEqual(previous_denied.status_code, 403)

    def test_minus_one_blocks_edit_and_delete(self):
        from django.utils import timezone
        from report_gen.models import Project, ProjectProgression

        project = Project.objects.get(natural_key="nk-patna")
        self.client.force_login(self.admin)
        self.client.post(
            f"/api/oauth/access/{self.editor.id}/",
            data={
                "district_ids": [self.patna.id],
                "modules": ["projects"],
                "can_view": True,
                "can_edit": True,
                "can_delete": True,
                "edit_always": False,
                "edit_days": -1,
                "delete_always": False,
                "delete_days": -1,
            },
            content_type="application/json",
        )
        row = ProjectProgression.objects.create(
            project=project,
            report_date=timezone.localdate(),
            created_by=self.editor,
        )

        self.client.force_login(self.editor)
        edit_denied = self.client.post(
            f"/api/app/report-gen/projects/{project.id}/progressions/{row.id}/",
            data={"comments": "blocked"},
            content_type="application/json",
        )
        self.assertEqual(edit_denied.status_code, 403)
        self.assertIn("not allowed", edit_denied.json()["error"])

        delete_denied = self.client.post(
            f"/api/app/report-gen/projects/{project.id}/progressions/{row.id}/delete/"
        )
        self.assertEqual(delete_denied.status_code, 403)
        self.assertIn("not allowed", delete_denied.json()["error"])


@override_settings(
    UI_VERSION="1.4.2",
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    },
)
class SoftwareVersionTests(TestCase):
    def test_version_is_public(self):
        response = self.client.get("/api/oauth/version/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"version": "1.4.2"})

    def test_missing_version_still_returns_ok(self):
        with override_settings(UI_VERSION=""):
            response = self.client.get("/api/oauth/version/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"version": ""})
