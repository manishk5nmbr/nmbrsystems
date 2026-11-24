"""Amount Bracket Dashboard: edges, blanks, dropped, scope, settings, and every bar
opening exactly that many rows in the Projects register."""

from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase, TestCase, override_settings

from report_gen.amount_brackets import (
    STATUS_KEYS,
    bracket_defs,
    bracket_index,
    parse_amount_band,
)
from report_gen.master_grid import CR_TO_RUPEES
from report_gen.models import District, Project, ProjectStatus, Scheme, SoftwareSetting
from report_gen.schema_models import AdministrativeApproval, ProjectAgreement
from report_gen.software_settings import (
    AMOUNT_BRACKET_EDGES_KEY,
    _parse_amount_bracket_edges,
    amount_bracket_edges,
)

URL = "/api/app/report-gen/amount-brackets/"
REGISTER_URL = "/api/app/report-gen/project-master/"
SETTINGS_URL = "/api/app/report-gen/software-settings/"
NO_TOOLBAR = {"SHOW_TOOLBAR_CALLBACK": lambda request: False}
EDGES = [Decimal(x) for x in ("0.5", "1", "5", "10", "50", "500")]


def _cr(text) -> Decimal:
    return Decimal(text) * CR_TO_RUPEES


class BracketTests(SimpleTestCase):
    def test_labels_and_bounds(self):
        defs = bracket_defs(EDGES)
        self.assertEqual(
            [item["label"] for item in defs],
            ["< 0.5", "0.5 – 1", "1 – 5", "5 – 10", "10 – 50", "50 – 500", "≥ 500"],
        )
        self.assertEqual((defs[0]["min_cr"], defs[0]["max_cr"]), (None, "0.5"))
        self.assertEqual((defs[-1]["min_cr"], defs[-1]["max_cr"]), ("500", None))

    def test_edge_goes_to_the_bracket_above(self):
        edges = [edge * CR_TO_RUPEES for edge in EDGES]
        labels = [item["label"] for item in bracket_defs(EDGES)]
        cases = {
            "0": "< 0.5",
            "0.4999": "< 0.5",
            "0.5": "0.5 – 1",
            "9.99": "5 – 10",
            "10": "10 – 50",
            "499.99": "50 – 500",
            "500": "≥ 500",
            "5540": "≥ 500",
        }
        for cr, label in cases.items():
            with self.subTest(cr=cr):
                self.assertEqual(labels[bracket_index(_cr(cr), edges)], label)

    def test_parse_amount_band(self):
        self.assertEqual(
            parse_amount_band("aa:10:50"),
            {"basis": "aa", "missing": False, "min": Decimal("10"), "max": Decimal("50")},
        )
        self.assertEqual(parse_amount_band("agreement::0.5")["max"], Decimal("0.5"))
        self.assertIsNone(parse_amount_band("aa:500:")["max"])
        self.assertTrue(parse_amount_band("aa:missing")["missing"])
        for bad in ("", "aa", "xx:1:2", "aa::", "aa:5:1", "aa:a:b", "aa:-1:2", "aa:1:2:3"):
            with self.subTest(bad=bad):
                self.assertIsNone(parse_amount_band(bad))

    def test_huge_amount_band_is_ignored(self):
        self.assertEqual(parse_amount_band("aa:1e999999:"), None)
        self.assertEqual(parse_amount_band("aa::1e999999"), None)
        self.assertIsNotNone(parse_amount_band("aa:100000:"))

    def test_edges_are_sorted_and_checked(self):
        self.assertEqual(
            _parse_amount_bracket_edges("10, 1, 0.5, 1"),
            [Decimal("0.5"), Decimal("1"), Decimal("10")],
        )
        for bad in ([], "abc", ["0"], ["-1"], [str(n) for n in range(1, 13)], ["1000000"]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    _parse_amount_bracket_edges(bad)


@override_settings(DEBUG_TOOLBAR_CONFIG=NO_TOOLBAR)
class AmountBracketViewTests(TestCase):
    def setUp(self):
        from authentication.models import User

        self.patna = District.objects.create(name_en="AB Patna")
        self.gaya = District.objects.create(name_en="AB Gaya")
        self.nhm = Scheme.objects.create(code="AB-NHM", name_en="NHM")
        self.xvfc = Scheme.objects.create(code="AB-XVFC", name_en="XV-FC")
        P = ProjectStatus
        self.small = self._project("small", P.COMPLETED, self.nhm, self.patna, aa="0.3")
        self.edge = self._project("edge", P.IN_PROGRESS, self.nhm, self.patna, aa="10")
        self.big = self._project("big", P.IN_TENDER, self.xvfc, self.gaya, aa="150")
        self.huge = self._project("huge", P.LAND_ISSUE, self.xvfc, self.gaya, aa="600")
        self.blank = self._project("blank", "", None, self.gaya)
        self.dropped = self._project("dropped", P.DROPPED, self.nhm, self.gaya, aa="2")
        su = User.objects.create_user(
            username="ab-su", email="ab-su@example.com", password="pass12345", role=User.Role.SU
        )
        self.client.force_login(su)

    def _project(self, name, status, scheme, district, aa=None):
        project = Project.objects.create(
            project_name=f"AB {name}",
            natural_key=f"nk-ab-{name}",
            scheme=scheme,
            district=district,
            status=status,
        )
        if aa is not None:
            AdministrativeApproval.objects.create(
                project=project, amount=_cr(aa), approval_date=date(2026, 6, 1)
            )
        return project

    def _get(self, **params):
        response = self.client.get(URL, params)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def _register(self, **params):
        response = self.client.get(REGISTER_URL, params)
        self.assertEqual(response.status_code, 200)
        return response.json()

    @staticmethod
    def _counts(payload):
        return {row["label"]: row["count"] for row in payload["brackets"]}

    def test_brackets_count_and_value(self):
        data = self._get()
        counts = self._counts(data)
        self.assertEqual(counts["< 0.5"], 1)
        self.assertEqual(counts["10 – 50"], 1)  # exactly 10 Cr
        self.assertEqual(counts["50 – 500"], 1)
        self.assertEqual(counts["≥ 500"], 1)
        self.assertEqual(counts["Amount not entered"], 1)
        self.assertEqual(counts["1 – 5"], 0)  # the dropped project is hidden by default
        self.assertEqual(data["dropped_count"], 1)
        summary = data["summary"]
        self.assertEqual(summary["total"], 5)
        self.assertEqual(summary["with_amount"], 4)
        self.assertEqual(summary["coverage_pct"], 80.0)
        self.assertEqual(summary["value_cr"], 760.3)
        self.assertEqual(summary["large_count"], 2)
        self.assertEqual(summary["large_value_cr"], 750.0)

    def test_segments_follow_status_order(self):
        data = self._get()
        self.assertEqual([row["key"] for row in data["statuses"]], list(STATUS_KEYS))
        bracket = next(row for row in data["brackets"] if row["label"] == "≥ 500")
        self.assertEqual(bracket["status"]["land_issue"], {"count": 1, "value_cr": 600.0})
        missing = next(row for row in data["brackets"] if row["missing"])
        self.assertEqual(missing["status"]["others"]["count"], 1)

    def test_include_dropped(self):
        data = self._get(include_dropped="1")
        self.assertEqual(data["summary"]["total"], 6)
        self.assertEqual(self._counts(data)["1 – 5"], 1)

    def test_latest_approval_is_counted(self):
        AdministrativeApproval.objects.create(
            project=self.small, amount=_cr("20"), approval_date=date(2026, 7, 1)
        )
        counts = self._counts(self._get())
        self.assertEqual(counts["< 0.5"], 0)
        self.assertEqual(counts["10 – 50"], 2)

    def test_agreement_basis_and_coverage(self):
        ProjectAgreement.objects.create(
            project=self.big, agreement_amount=_cr("3"), agreement_date=date(2026, 6, 1)
        )
        data = self._get(basis="agreement")
        self.assertEqual(data["basis"], "agreement")
        self.assertEqual(self._counts(data)["1 – 5"], 1)
        self.assertEqual(self._counts(data)["Amount not entered"], 4)
        self.assertEqual(data["summary"]["coverage_pct"], 20.0)

    def test_unknown_basis_falls_back_to_aa(self):
        self.assertEqual(self._get(basis="nope")["basis"], "aa")

    def test_scheme_and_district_filters(self):
        data = self._get(scheme=self.xvfc.id)
        self.assertEqual(data["summary"]["total"], 2)
        data = self._get(district=self.patna.id)
        self.assertEqual(data["summary"]["total"], 2)

    def test_scheme_matrix(self):
        rows = {row["label"]: row for row in self._get()["scheme_matrix"]}
        self.assertEqual(rows["NHM"]["total"], 2)
        self.assertEqual(rows["XV-FC"]["total"], 2)
        self.assertEqual(rows["No scheme"]["cells"]["missing"]["count"], 1)
        self.assertEqual(self._get()["scheme_matrix"][-1]["label"], "No scheme")

    def test_saved_edges_change_the_brackets(self):
        SoftwareSetting.objects.create(key=AMOUNT_BRACKET_EDGES_KEY, value=["100"])
        data = self._get()
        self.assertEqual(data["edges_cr"], ["100"])
        self.assertEqual(self._counts(data), {"< 100": 2, "≥ 100": 2, "Amount not entered": 1})

    def test_bad_saved_edges_fall_back_to_defaults(self):
        SoftwareSetting.objects.create(key=AMOUNT_BRACKET_EDGES_KEY, value="junk")
        self.assertEqual(amount_bracket_edges(), EDGES)

    def test_settings_endpoint_saves_and_rejects(self):
        response = self.client.post(
            SETTINGS_URL, {"amount_bracket_edges": ["1", "10"]}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["amount_bracket_edges"], ["1", "10"])
        response = self.client.post(
            SETTINGS_URL, {"amount_bracket_edges": ["0"]}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)

    def test_every_segment_matches_its_register_count(self):
        data = self._get()
        for bracket in data["brackets"]:
            band = (
                "aa:missing"
                if bracket["missing"]
                else f"aa:{bracket['min_cr'] or ''}:{bracket['max_cr'] or ''}"
            )
            with self.subTest(bracket=bracket["label"]):
                self.assertEqual(
                    self._register(amount_band=band, exclude_dropped="1")["count"],
                    bracket["count"],
                )
            for status, cell in bracket["status"].items():
                with self.subTest(bracket=bracket["label"], status=status):
                    self.assertEqual(
                        self._register(
                            amount_band=band, status_key=status, exclude_dropped="1"
                        )["count"],
                        cell["count"],
                    )

    def test_register_chips_name_the_amount_filter(self):
        data = self._register(amount_band="aa:10:50", exclude_dropped="1")
        self.assertEqual(
            data["dashboard_filters"],
            [
                {"param": "amount_band", "label": "A.A. amount 10 – 50 Cr"},
                {"param": "exclude_dropped", "label": "Dropped excluded"},
            ],
        )
        self.assertEqual(
            self._register(amount_band="aa:missing")["dashboard_filters"][0]["label"],
            "A.A. amount not entered",
        )

    def test_bad_band_is_ignored(self):
        data = self._register(amount_band="aa:9:1")
        self.assertEqual(data["count"], 6)
        self.assertEqual(data["dashboard_filters"], [])

    def test_huge_band_does_not_break_the_register(self):
        for band in ("aa:1e999999:", "aa::1e999999"):
            with self.subTest(band=band):
                data = self._register(amount_band=band)
                self.assertEqual(data["count"], 6)
                self.assertEqual(data["dashboard_filters"], [])

    def test_district_scope_applies(self):
        from authentication.models import User, UserAccess

        reader = User.objects.create_user(
            username="ab-reader",
            email="ab-reader@example.com",
            password="pass12345",
            role=User.Role.READER,
        )
        access = UserAccess.objects.create(user=reader, all_districts=False, can_view=True)
        access.districts.add(self.patna)
        self.client.force_login(reader)
        data = self._get()
        self.assertEqual(data["summary"]["total"], 2)
        self.assertEqual([row["name"] for row in data["districts"]], ["AB Patna"])
