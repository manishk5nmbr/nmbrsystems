from django.core.management.base import BaseCommand

from report_gen.scheme_dashboard import capture_status_snapshot


class Command(BaseCommand):
    help = (
        "Save this month's project status counts per scheme and district for the "
        "Scheme Wise Dashboard trend. Schedule it daily (e.g. 23:30): each run replaces "
        "only the running month, so the last run of a month becomes its final point."
    )

    def handle(self, *args, **options):
        rows = capture_status_snapshot()
        self.stdout.write(
            self.style.SUCCESS(f"Saved {rows} scheme status snapshot rows")
        )
