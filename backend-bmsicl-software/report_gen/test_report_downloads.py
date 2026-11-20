from datetime import datetime, timedelta
from unittest import mock

from authentication.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import InteractivePreset, ReportDownload

NO_TOOLBAR = override_settings(
    DEBUG_TOOLBAR_CONFIG={
        "SHOW_TOOLBAR_CALLBACK": lambda request: False,
        "IS_RUNNING_TESTS": False,
    }
)

STATS = "/api/app/report-gen/report-downloads/stats/"
EXPORT = "/api/app/report-gen/report-downloads/export/"


def make_user(name, role=User.Role.EDITOR):
    return User.objects.create_user(
        username=name, email=f"{name}@example.com", password="pass12345", role=role
    )


def make_download(user, key, name, kind="excel", days_ago=0, **extra):
    extra.setdefault("is_global", True)
    row = ReportDownload.objects.create(
        user=user,
        user_name=user.username if user else "",
        kind=kind,
        report_key=key,
        report_name=name,
        **extra,
    )
    stamp = timezone.now() - timedelta(days=days_ago)
    ReportDownload.objects.filter(pk=row.pk).update(created_date=stamp)
    return row


@NO_TOOLBAR
class ReportDownloadLoggingTests(TestCase):
    def setUp(self):
        self.user = make_user("dl-user")
        self.client.force_login(self.user)

    def test_interactive_download_is_logged_with_preset_and_filters(self):
        preset = InteractivePreset.objects.create(title="Major projects", sheet_by="")
        with mock.patch(
            "report_gen.views.interactive_export_response"
        ) as build, mock.patch("report_gen.views._interactive_payload") as payload:
            from django.http import HttpResponse

            response = HttpResponse(
                b"x",
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            response["Content-Disposition"] = 'attachment; filename="a.xlsx"'
            build.return_value = response
            payload.return_value = ({"sheet": ""}, None, {"rows": []})
            body = {
                "preset_id": preset.id,
                "sheet_by": "",
                "filters": {"district": "Patna"},
            }
            # _interactive_payload is mocked, so the body only feeds the logger.
            result = self.client.post(
                "/api/app/report-gen/interactive/export/",
                body,
                content_type="application/json",
            )
        self.assertEqual(result.status_code, 200)
        row = ReportDownload.objects.get()
        self.assertEqual(row.kind, "excel")
        self.assertEqual(row.report_key, f"ipreset:{preset.id}")
        self.assertEqual(row.report_name, "Major projects")
        self.assertEqual(row.user, self.user)
        self.assertIn("District: Patna", row.filters_text)
        self.assertEqual(row.file_name, "a.xlsx")
        self.assertFalse(row.is_global)

    def test_failed_download_is_not_logged(self):
        with mock.patch(
            "report_gen.views._interactive_payload", side_effect=ValueError("bad")
        ):
            result = self.client.post(
                "/api/app/report-gen/interactive/export/",
                {},
                content_type="application/json",
            )
        self.assertEqual(result.status_code, 400)
        self.assertEqual(ReportDownload.objects.count(), 0)

    def test_logging_failure_never_blocks_the_download(self):
        from django.http import HttpResponse

        response = HttpResponse(
            b"x",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = 'attachment; filename="a.xlsx"'
        with mock.patch(
            "report_gen.views.interactive_export_response", return_value=response
        ), mock.patch(
            "report_gen.views._interactive_payload",
            return_value=({}, None, {"rows": []}),
        ), mock.patch(
            "report_gen.downloads.ReportDownload.objects.create",
            side_effect=RuntimeError("db down"),
        ):
            result = self.client.post(
                "/api/app/report-gen/interactive/export/",
                {},
                content_type="application/json",
            )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(ReportDownload.objects.count(), 0)


@NO_TOOLBAR
class ReportDownloadStatsTests(TestCase):
    def setUp(self):
        self.su = make_user("dl-su", User.Role.SU)
        self.editor = make_user("dl-editor")
        self.client.force_login(self.su)

    def test_only_super_user_can_read(self):
        self.client.force_login(self.editor)
        self.assertEqual(self.client.get(STATS).status_code, 403)
        self.assertEqual(self.client.get(EXPORT).status_code, 403)

    def test_cards_and_report_table(self):
        make_download(self.su, "report:R1", "R1 – Major projects", days_ago=1)
        make_download(self.su, "report:R1", "R1 – Major projects", days_ago=2)
        make_download(self.editor, "report:R1", "R1 – Major projects", days_ago=2)
        make_download(self.editor, "ppt:review", "Review deck", kind="ppt", days_ago=3)
        data = self.client.get(STATS).json()
        cards = data["cards"]
        self.assertEqual(cards["total"], 4)
        self.assertEqual(cards["excel"], 3)
        self.assertEqual(cards["ppt"], 1)
        row = next(item for item in data["reports"] if item["key"] == "report:R1")
        self.assertEqual(row["downloads"], 3)
        self.assertEqual(row["users"], 2)
        self.assertEqual(data["recent"]["count"], 4)

    def test_never_downloaded_reports_are_listed_with_zero(self):
        InteractivePreset.objects.create(title="Unused preset", is_global=True)
        data = self.client.get(STATS).json()
        row = next(item for item in data["reports"] if item["name"] == "Unused preset")
        self.assertEqual(row["downloads"], 0)
        self.assertEqual(data["cards"]["reports_downloaded"], 0)
        self.assertGreater(data["cards"]["reports_total"], 0)

    def test_date_range_and_previous_period(self):
        make_download(self.su, "report:R1", "R1", days_ago=1)
        make_download(self.su, "report:R1", "R1", days_ago=40)
        today = timezone.localdate()
        start = (today - timedelta(days=9)).isoformat()
        data = self.client.get(STATS, {"from": start, "to": today.isoformat()}).json()
        self.assertEqual(data["cards"]["total"], 1)
        self.assertEqual(data["cards"]["previous_total"], 0)
        self.assertIsNone(data["cards"]["change_pct"])

    def test_weekly_series_has_a_point_for_every_week(self):
        make_download(self.su, "report:R1", "R1", days_ago=0)
        today = timezone.localdate()
        data = self.client.get(
            STATS,
            {"from": (today - timedelta(days=20)).isoformat(), "to": today.isoformat()},
        ).json()
        self.assertGreaterEqual(len(data["weekly"]), 3)
        self.assertEqual(sum(item["excel"] for item in data["weekly"]), 1)

    def test_recent_list_filters_by_report(self):
        make_download(self.su, "report:R1", "R1")
        make_download(self.su, "ppt:review", "Review deck", kind="ppt")
        data = self.client.get(STATS, {"report_key": "ppt:review"}).json()
        self.assertEqual(data["recent"]["count"], 1)
        self.assertEqual(data["recent"]["items"][0]["report_name"], "Review deck")
        self.assertEqual(data["cards"]["total"], 2)

    def test_export_is_an_excel_file(self):
        make_download(self.su, "report:R1", "R1")
        response = self.client.get(EXPORT)
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])


class ReportDownloadScopeResolverTests(TestCase):
    """Global / Personal is decided when the download happens."""

    def setUp(self):
        self.user = make_user("dl-scope")
        self.client.force_login(self.user)

    def resolve(self, payload):
        from .downloads import resolve_interactive

        return resolve_interactive(None, payload, {})

    def test_global_preset_counts_as_global(self):
        preset = InteractivePreset.objects.create(title="Shared", is_global=True)
        found = self.resolve({"preset_id": preset.id})
        self.assertTrue(found["is_global"])

    def test_private_preset_counts_as_personal(self):
        preset = InteractivePreset.objects.create(title="Mine", is_global=False)
        found = self.resolve({"preset_id": preset.id})
        self.assertFalse(found["is_global"])

    def test_unsaved_interactive_view_counts_as_personal(self):
        self.assertFalse(self.resolve({"sheet_by": "district"})["is_global"])

    def test_unsaved_ppt_view_counts_as_personal(self):
        from .downloads import resolve_presentation

        found = resolve_presentation(None, {"template": "scheme_abstract"}, {})
        self.assertFalse(found["is_global"])

    def test_global_status_is_kept_when_the_preset_is_unshared_later(self):
        preset = InteractivePreset.objects.create(title="Shared", is_global=True)
        make_download(
            self.user,
            f"ipreset:{preset.id}",
            "Shared",
            is_global=self.resolve({"preset_id": preset.id})["is_global"],
        )
        InteractivePreset.objects.filter(pk=preset.pk).update(is_global=False)
        self.assertTrue(ReportDownload.objects.get().is_global)

    def test_built_in_exports_count_as_global(self):
        from .downloads import (
            resolve_ingest_export,
            resolve_preview_report,
            resolve_register,
        )

        request = mock.Mock(GET={})
        self.assertTrue(resolve_register(request, {}, {})["is_global"])
        self.assertTrue(resolve_ingest_export(request, {}, {})["is_global"])
        self.assertTrue(
            resolve_preview_report(request, {}, {"code": "r1"})["is_global"]
        )


@NO_TOOLBAR
class ReportDownloadScopeStatsTests(TestCase):
    def setUp(self):
        self.su = make_user("sc-su", User.Role.SU)
        self.editor = make_user("sc-editor")
        self.client.force_login(self.su)
        make_download(self.su, "report:R1", "R1 – Major projects")
        make_download(self.editor, "report:R1", "R1 – Major projects")
        make_download(
            self.editor, "interactive:none", "Interactive Excel", is_global=False
        )
        make_download(self.editor, "ppt:custom", "My deck", kind="ppt", is_global=False)

    def test_default_scope_is_global_only(self):
        data = self.client.get(STATS).json()
        self.assertEqual(data["scope"], "global")
        self.assertEqual(data["cards"]["total"], 2)
        self.assertEqual(data["cards"]["ppt"], 0)
        names = {row["name"] for row in data["reports"] if row["downloads"]}
        self.assertEqual(names, {"R1 – Major projects"})
        self.assertEqual(data["recent"]["count"], 2)

    def test_personal_scope_counts_only_personal(self):
        data = self.client.get(STATS, {"scope": "personal"}).json()
        self.assertEqual(data["scope"], "personal")
        self.assertEqual(data["cards"]["total"], 2)
        self.assertEqual(data["cards"]["excel"], 1)
        self.assertEqual(data["cards"]["ppt"], 1)
        self.assertEqual(data["recent"]["count"], 2)
        self.assertTrue(all(not i["is_global"] for i in data["recent"]["items"]))
        names = {row["name"] for row in data["reports"] if row["downloads"]}
        self.assertEqual(names, {"Interactive Excel", "My deck"})

    def test_all_scope_includes_global_and_personal(self):
        data = self.client.get(STATS, {"scope": "all"}).json()
        self.assertEqual(data["scope"], "all")
        self.assertEqual(data["cards"]["total"], 4)
        self.assertEqual(data["cards"]["excel"], 3)
        self.assertEqual(data["cards"]["ppt"], 1)
        self.assertEqual(data["recent"]["count"], 4)
        flags = sorted(i["is_global"] for i in data["recent"]["items"])
        self.assertEqual(flags, [False, False, True, True])

    def test_all_scope_never_downloaded_list_has_both_kinds(self):
        InteractivePreset.objects.create(title="Private unused", is_global=False)
        InteractivePreset.objects.create(title="Shared unused", is_global=True)
        names = {
            r["name"]
            for r in self.client.get(STATS, {"scope": "all"}).json()["reports"]
        }
        self.assertIn("Private unused", names)
        self.assertIn("Shared unused", names)

    def test_all_scope_equals_global_plus_personal(self):
        def total(scope):
            return self.client.get(STATS, {"scope": scope}).json()["cards"]["total"]

        self.assertEqual(total("all"), total("global") + total("personal"))

    def test_all_scope_by_user_and_previous_period(self):
        make_download(self.su, "report:R1", "R1", days_ago=60)
        make_download(
            self.su, "interactive:none", "Adhoc", days_ago=60, is_global=False
        )
        today = timezone.localdate()
        wide = {
            "from": (today - timedelta(days=39)).isoformat(),
            "to": today.isoformat(),
            "scope": "all",
        }
        data = self.client.get(STATS, wide).json()
        self.assertEqual(data["cards"]["previous_total"], 2)
        rows = {row["name"]: row for row in data["users"]}
        self.assertEqual(rows["sc-editor"]["downloads"], 3)

    def test_export_in_all_scope_has_everything(self):
        from io import BytesIO

        from openpyxl import load_workbook

        book = load_workbook(BytesIO(self.client.get(EXPORT, {"scope": "all"}).content))
        self.assertEqual(book["Downloads"].max_row, 1 + 4)
        label = [
            row[1].value
            for row in book["Summary"].iter_rows()
            if row[0].value == "Scope"
        ]
        self.assertEqual(label, ["All (incl. personal)"])
        column = [row[4].value for row in book["Downloads"].iter_rows(min_row=2)]
        self.assertEqual(sorted(column), ["Global", "Global", "Personal", "Personal"])

    def test_unknown_scope_falls_back_to_global(self):
        data = self.client.get(STATS, {"scope": "bogus"}).json()
        self.assertEqual(data["scope"], "global")
        self.assertEqual(data["cards"]["total"], 2)

    def test_weekly_chart_follows_scope(self):
        glob = self.client.get(STATS).json()["weekly"]
        everything = self.client.get(STATS, {"scope": "personal"}).json()["weekly"]
        self.assertEqual(sum(w["excel"] + w["ppt"] for w in glob), 2)
        self.assertEqual(sum(w["excel"] + w["ppt"] for w in everything), 2)

    def test_never_downloaded_list_follows_scope(self):
        InteractivePreset.objects.create(title="Private unused", is_global=False)
        InteractivePreset.objects.create(title="Shared unused", is_global=True)
        glob = {r["name"] for r in self.client.get(STATS).json()["reports"]}
        everything = {
            r["name"]
            for r in self.client.get(STATS, {"scope": "personal"}).json()["reports"]
        }
        self.assertIn("Shared unused", glob)
        self.assertNotIn("Private unused", glob)
        self.assertIn("Private unused", everything)
        self.assertNotIn("Shared unused", everything)

    def test_previous_period_follows_scope(self):
        make_download(self.su, "report:R1", "R1", days_ago=60)
        make_download(
            self.su, "interactive:none", "Adhoc", days_ago=60, is_global=False
        )
        today = timezone.localdate()
        wide = {
            "from": (today - timedelta(days=39)).isoformat(),
            "to": today.isoformat(),
        }
        glob = self.client.get(STATS, wide).json()["cards"]
        everything = self.client.get(STATS, {**wide, "scope": "personal"}).json()[
            "cards"
        ]
        self.assertEqual(glob["previous_total"], 1)
        self.assertEqual(everything["previous_total"], 1)

    def test_export_follows_scope(self):
        from io import BytesIO

        from openpyxl import load_workbook

        def sheets(params):
            response = self.client.get(EXPORT, params)
            self.assertEqual(response.status_code, 200)
            return load_workbook(BytesIO(response.content))

        glob = sheets({})
        everything = sheets({"scope": "personal"})
        self.assertEqual(glob["Downloads"].max_row, 1 + 2)
        self.assertEqual(everything["Downloads"].max_row, 1 + 2)
        scope_cell = [
            row[1].value
            for row in glob["Summary"].iter_rows()
            if row[0].value == "Scope"
        ]
        self.assertEqual(scope_cell, ["Global only"])
        personal_cell = [
            row[1].value
            for row in everything["Summary"].iter_rows()
            if row[0].value == "Scope"
        ]
        self.assertEqual(personal_cell, ["Personal only"])
        glob_column = [row[4].value for row in glob["Downloads"].iter_rows(min_row=2)]
        personal_column = [
            row[4].value for row in everything["Downloads"].iter_rows(min_row=2)
        ]
        self.assertEqual(glob_column, ["Global", "Global"])
        self.assertEqual(personal_column, ["Personal", "Personal"])


@NO_TOOLBAR
class ReportDownloadByUserTests(TestCase):
    def setUp(self):
        self.su = make_user("bu-su", User.Role.SU)
        self.amit = make_user("bu-amit")
        self.priya = make_user("bu-priya")
        self.client.force_login(self.su)
        make_download(self.amit, "report:R1", "R1", days_ago=3)
        make_download(self.amit, "report:R1", "R1", days_ago=2)
        make_download(self.amit, "ppt:review", "Review deck", kind="ppt", days_ago=1)
        make_download(self.priya, "report:R1", "R1", days_ago=1)
        make_download(
            self.priya, "interactive:none", "Adhoc", is_global=False, days_ago=1
        )

    def rows(self, params=None):
        data = self.client.get(STATS, params or {}).json()
        return {row["name"]: row for row in data["users"]}

    def test_counts_per_user(self):
        rows = self.rows()
        amit = rows["bu-amit"]
        self.assertEqual(amit["downloads"], 3)
        self.assertEqual(amit["excel"], 2)
        self.assertEqual(amit["ppt"], 1)
        self.assertEqual(amit["reports"], 2)
        self.assertIsNotNone(amit["last"])
        self.assertEqual(amit["user_id"], self.amit.id)

    def test_users_are_sorted_by_total_downloads(self):
        data = self.client.get(STATS).json()
        self.assertEqual(
            [row["name"] for row in data["users"]], ["bu-amit", "bu-priya"]
        )

    def test_by_user_follows_scope(self):
        self.assertEqual(self.rows()["bu-priya"]["downloads"], 1)
        personal = self.rows({"scope": "personal"})
        self.assertEqual(set(personal), {"bu-priya"})
        self.assertEqual(personal["bu-priya"]["downloads"], 1)

    def test_by_user_follows_date_range(self):
        today = timezone.localdate()
        rows = self.rows(
            {"from": (today - timedelta(days=1)).isoformat(), "to": today.isoformat()}
        )
        self.assertEqual(rows["bu-amit"]["downloads"], 1)

    def test_user_with_no_downloads_is_not_listed(self):
        self.assertNotIn(self.su.username, self.rows())

    def test_recent_list_filters_by_user(self):
        data = self.client.get(STATS, {"user_id": self.amit.id}).json()
        self.assertEqual(data["recent"]["count"], 3)
        self.assertTrue(
            all(i["user_id"] == self.amit.id for i in data["recent"]["items"])
        )
        # cards and tables are not narrowed by the user filter
        self.assertEqual(data["cards"]["total"], 4)
        self.assertEqual(len(data["users"]), 2)

    def test_user_filter_respects_scope(self):
        data = self.client.get(STATS, {"user_id": self.priya.id}).json()
        self.assertEqual(data["recent"]["count"], 1)
        self.assertEqual(data["recent"]["items"][0]["report_name"], "R1")
        data = self.client.get(
            STATS, {"user_id": self.priya.id, "scope": "personal"}
        ).json()
        self.assertEqual(data["recent"]["count"], 1)
        self.assertEqual(data["recent"]["items"][0]["report_name"], "Adhoc")
        # Amit has no personal downloads, so he has nothing in this scope.
        data = self.client.get(
            STATS, {"user_id": self.amit.id, "scope": "personal"}
        ).json()
        self.assertEqual(data["recent"]["count"], 0)

    def test_export_has_a_by_user_sheet(self):
        from io import BytesIO

        from openpyxl import load_workbook

        response = self.client.get(EXPORT)
        book = load_workbook(BytesIO(response.content))
        self.assertIn("By user", book.sheetnames)
        sheet = book["By user"]
        header = [cell.value for cell in sheet[1]]
        self.assertEqual(
            header,
            [
                "User",
                "Total downloads",
                "Excel downloads",
                "PPT downloads",
                "Distinct reports",
                "Last download",
            ],
        )
        by_name = {row[0].value: row for row in sheet.iter_rows(min_row=2)}
        self.assertEqual(by_name["bu-amit"][1].value, 3)
        self.assertEqual(by_name["bu-amit"][2].value, 2)
        self.assertEqual(by_name["bu-amit"][3].value, 1)
        self.assertEqual(by_name["bu-amit"][4].value, 2)


def make_download_on(user, key, name, when, kind="excel", **extra):
    """A download made at a fixed moment (noon, so no day-boundary surprises)."""
    row = make_download(user, key, name, kind=kind, **extra)
    stamp = timezone.make_aware(datetime(*when, 12, 0))
    ReportDownload.objects.filter(pk=row.pk).update(created_date=stamp)
    return row


@NO_TOOLBAR
class ReportDownloadPeriodTests(TestCase):
    """The chart can show weeks, months or financial-year quarters."""

    RANGE = {"from": "2026-01-01", "to": "2026-11-20"}

    def setUp(self):
        self.su = make_user("pd-su", User.Role.SU)
        self.client.force_login(self.su)
        make_download_on(self.su, "report:R1", "R1", (2026, 1, 15))
        make_download_on(self.su, "report:R1", "R1", (2026, 3, 31), kind="ppt")
        make_download_on(self.su, "report:R1", "R1", (2026, 4, 1))
        make_download_on(self.su, "report:R1", "R1", (2026, 7, 10))
        make_download_on(self.su, "report:R1", "R1", (2026, 11, 5), kind="ppt")

    def stats(self, **extra):
        return self.client.get(STATS, {**self.RANGE, **extra}).json()

    def test_monthly_series_has_every_month_in_range(self):
        monthly = self.stats()["monthly"]
        self.assertEqual(len(monthly), 11)
        self.assertEqual(monthly[0]["label"], "Jan 2026")
        self.assertEqual(monthly[-1]["label"], "Nov 2026")
        by_label = {m["label"]: m for m in monthly}
        self.assertEqual(by_label["Jan 2026"]["excel"], 1)
        self.assertEqual(by_label["Mar 2026"]["ppt"], 1)
        self.assertEqual(by_label["Apr 2026"]["excel"], 1)
        self.assertEqual(by_label["Feb 2026"]["excel"] + by_label["Feb 2026"]["ppt"], 0)
        self.assertEqual(by_label["Nov 2026"]["ppt"], 1)

    def test_quarters_follow_the_financial_year(self):
        quarterly = {q["label"]: q for q in self.stats()["quarterly"]}
        self.assertEqual(
            list(quarterly),
            ["Q4 FY25–26", "Q1 FY26–27", "Q2 FY26–27", "Q3 FY26–27"],
        )
        q4 = quarterly["Q4 FY25–26"]  # Jan-Mar 2026
        self.assertEqual((q4["excel"], q4["ppt"]), (1, 1))
        self.assertEqual(q4["start"], "2026-01-01")
        q1 = quarterly["Q1 FY26–27"]  # Apr-Jun 2026
        self.assertEqual((q1["excel"], q1["ppt"]), (1, 0))
        self.assertEqual(q1["start"], "2026-04-01")
        q2 = quarterly["Q2 FY26–27"]  # Jul-Sep 2026
        self.assertEqual((q2["excel"], q2["ppt"]), (1, 0))
        q3 = quarterly["Q3 FY26–27"]  # Oct-Dec 2026
        self.assertEqual((q3["excel"], q3["ppt"]), (0, 1))
        self.assertEqual(q3["start"], "2026-10-01")

    def test_march_31_and_april_1_fall_in_different_quarters(self):
        quarterly = {q["label"]: q for q in self.stats()["quarterly"]}
        self.assertEqual(quarterly["Q4 FY25–26"]["ppt"], 1)  # 31 March
        self.assertEqual(quarterly["Q1 FY26–27"]["excel"], 1)  # 1 April

    def test_all_three_series_add_up_to_the_card_total(self):
        data = self.stats()
        total = data["cards"]["total"]
        self.assertEqual(total, 5)
        for key in ("weekly", "monthly", "quarterly"):
            self.assertEqual(sum(p["excel"] + p["ppt"] for p in data[key]), total, key)

    def test_every_period_has_start_and_label(self):
        data = self.stats()
        for key in ("weekly", "monthly", "quarterly"):
            for period in data[key]:
                self.assertTrue(period["start"])
                self.assertTrue(period["label"])

    def test_weekly_series_keeps_its_old_fields(self):
        week = self.stats()["weekly"][0]
        self.assertIn("week_start", week)
        self.assertIn("week", week)

    def test_short_range_inside_one_month_and_quarter(self):
        data = self.client.get(STATS, {"from": "2026-11-01", "to": "2026-11-20"}).json()
        self.assertEqual([m["label"] for m in data["monthly"]], ["Nov 2026"])
        self.assertEqual([q["label"] for q in data["quarterly"]], ["Q3 FY26–27"])
        self.assertEqual(data["monthly"][0]["ppt"], 1)

    def test_periods_follow_the_scope(self):
        make_download_on(
            self.su, "interactive:none", "Adhoc", (2026, 11, 6), is_global=False
        )
        glob = self.stats()
        personal = self.stats(scope="personal")
        everything = self.stats(scope="all")

        def total(data, key):
            return sum(p["excel"] + p["ppt"] for p in data[key])

        for key in ("weekly", "monthly", "quarterly"):
            self.assertEqual(total(glob, key), 5, key)
            self.assertEqual(total(personal, key), 1, key)
            self.assertEqual(total(everything, key), 6, key)

    def test_export_has_months_and_quarters_sheet(self):
        from io import BytesIO

        from openpyxl import load_workbook

        response = self.client.get(EXPORT, self.RANGE)
        book = load_workbook(BytesIO(response.content))
        sheet = book["Months and quarters"]
        rows = [[cell.value for cell in row] for row in sheet.iter_rows(min_row=2)]
        self.assertEqual(len([r for r in rows if r[0] == "Month"]), 11)
        quarters = [r for r in rows if r[0] == "Quarter (FY)"]
        self.assertEqual(len(quarters), 4)
        self.assertEqual(quarters[0][1], "Q4 FY25–26")
        self.assertEqual(sum(r[5] for r in quarters), 5)
