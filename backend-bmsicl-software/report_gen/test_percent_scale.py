"""Percent columns in sheets without a Project Code: the scale is decided per
column, so 1 in a whole-percent column is 1%, not 100%."""

from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import TestCase
from openpyxl import Workbook

from report_gen.parser import parse_district_wise

HEADERS = [
    "District Name",
    "Name of Project",
    "Present Physical (%)",
    "Present Financial (%)",
]


class PercentColumnScaleTests(TestCase):
    def _parse(self, rows):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "All Project"
        sheet.append(HEADERS)
        for row in rows:
            sheet.append(row)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "percent-scale.xlsx"
            workbook.save(path)
            return parse_district_wise(path)

    def _values(self, parsed):
        return [(row.physical_pct, row.financial_pct) for row in parsed]

    def test_one_stays_one_when_column_has_whole_percents(self):
        parsed = self._parse(
            [
                ["Araria", "HWC A", 1, 0],
                ["Bhojpur", "HWC B", 10, 1],
                ["Jamui", "HWC C", 2, 5],
            ]
        )
        self.assertEqual(
            self._values(parsed),
            [
                (Decimal("1"), Decimal("0")),
                (Decimal("10"), Decimal("1")),
                (Decimal("2"), Decimal("5")),
            ],
        )

    def test_only_zero_and_one_are_whole_percents(self):
        parsed = self._parse(
            [
                ["Araria", "HWC A", 1, 1],
                ["Banka", "HWC B", 0, None],
                ["Jamui", "HWC C", None, 0],
            ]
        )
        self.assertEqual(
            self._values(parsed),
            [
                (Decimal("1"), Decimal("1")),
                (Decimal("0"), None),
                (None, Decimal("0")),
            ],
        )

    def test_fraction_column_is_rescaled(self):
        parsed = self._parse(
            [
                ["Araria", "HWC A", 0.45, 0.2],
                ["Banka", "HWC B", 1, 0.5],
                ["Jamui", "HWC C", 0, 1],
            ]
        )
        self.assertEqual(
            self._values(parsed),
            [
                (Decimal("45"), Decimal("20")),
                (Decimal("100"), Decimal("50")),
                (Decimal("0"), Decimal("100")),
            ],
        )

    def test_each_column_decides_its_own_scale(self):
        parsed = self._parse(
            [
                ["Araria", "HWC A", 1, 0.5],
                ["Banka", "HWC B", 20, 1],
            ]
        )
        self.assertEqual(
            self._values(parsed),
            [
                (Decimal("1"), Decimal("50")),
                (Decimal("20"), Decimal("100")),
            ],
        )
