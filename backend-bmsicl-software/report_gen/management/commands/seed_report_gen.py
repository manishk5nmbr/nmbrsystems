from django.core.management.base import BaseCommand

from report_gen.services import seed_reference_data


class Command(BaseCommand):
    help = "Seed report_gen districts, schemes, facility types, and official Vidhan Sabha/block names."

    def handle(self, *args, **options):
        counts = seed_reference_data()
        self.stdout.write(self.style.SUCCESS(f"Seeded report_gen reference data: {counts}"))
