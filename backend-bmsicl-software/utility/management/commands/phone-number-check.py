import csv
import logging

import phonenumbers
from django.conf import settings
from django.core.management.base import BaseCommand

# from django.contrib.auth.models import User -- DO NOT USE THIS.
from authentication.models import User
from BMSICL.constants import CustomExceptions
from BMSICL.settings import BASE_DIR


class Command(BaseCommand):
    """
    USAGE - python manage.py createadmin
    """

    def handle(self, *args, **options):
        return  # uncomment in local

        data = []
        phone_numbers = User.objects.all().values_list("phone_number")
        for pn in phone_numbers:
            if pn[0] in CustomExceptions.NULL_VARS:
                continue

            try:
                z = phonenumbers.parse(f"+{pn[0]}", None)
                if not phonenumbers.is_valid_number(z):
                    data.append({"phone_number": pn[0], "status": "invalid"})
            except Exception as e:
                data.append({"phone_number": pn[0], "status": "corrupt"})

        csv_file_path = str(BASE_DIR) + "/invalid_phone_numbers.csv"

        # Write the invalid phone numbers to a CSV file
        with open(csv_file_path, "w", newline="") as csvfile:
            fieldnames = ["phone_number", "status"]
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)

            # Write the header
            writer.writeheader()

            # Write the data
            writer.writerows(data)

        print(f"Phone numbers and their status exported to {csv_file_path}")
