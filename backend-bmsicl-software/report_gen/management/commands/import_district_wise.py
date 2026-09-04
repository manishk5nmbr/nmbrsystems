from datetime import datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from report_gen.parser import parse_district_wise
from report_gen.services import apply_import_batch, create_import_batch, seed_reference_data

# bmsicl-software/backend-bmsicl-software/report_gen/management/commands/this.py
SOFTWARE_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_XLSX = (
    SOFTWARE_ROOT / "report-gen" / "docs" / "District wise report-29.07.2026.xlsx"
)


class Command(BaseCommand):
    help = "Import a District-wise Excel register into report_gen."

    def add_arguments(self, parser):
        parser.add_argument(
            "xlsx",
            nargs="?",
            default=str(DEFAULT_XLSX),
            help="Path to District-wise .xlsx (defaults to report-gen/docs/…)",
        )
        parser.add_argument("--as-on", required=True, help="YYYY-MM-DD")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        path = Path(options["xlsx"])
        if not path.exists():
            raise CommandError(f"File not found: {path}")
        as_on = datetime.strptime(options["as_on"], "%Y-%m-%d").date()
        seed_reference_data()
        parsed = parse_district_wise(path)
        batch = create_import_batch(path=path, as_on_date=as_on, user=None, parsed_rows=parsed)
        self.stdout.write(f"Batch {batch.id}: {batch.row_count} rows, {batch.warning_count} issues")
        if options["apply"]:
            result = apply_import_batch(batch)
            self.stdout.write(self.style.SUCCESS(f"Applied: {result}"))
