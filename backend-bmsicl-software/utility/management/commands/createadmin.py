import logging

from django.conf import settings
from django.core.management.base import BaseCommand

# from django.contrib.auth.models import User -- DO NOT USE THIS.
from authentication.models import User


class Command(BaseCommand):
    """
    USAGE - python manage.py createadmin
    """

    def handle(self, *args, **options):
        try:
            if User.objects.count() == 0:
                admin = User.objects.create_superuser(
                    email=settings.EMAIL_HOST_USER,
                    username=settings.ADMIN_USER_NAME,
                    password=settings.ADMIN_PASSWORD,
                )
                admin.is_active = True
                admin.is_admin = True
                admin.save()
                logging.info("Created Admin User")
            else:
                logging.info("Admin Users already exist. NOT creating admin user.")
        except Exception as e:
            logging.warning("NOT creating admin user - {}".format(e))
