from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models

from BMSICL.constants import Gender


class User(AbstractUser):


    gender = models.CharField(
        null=True, blank=True, max_length=3, choices=Gender.GENDER_TYPES, default=" "
    )
    profile_pic = models.ImageField(upload_to='profile_pics/', null=True, blank=True)

    email_regex = RegexValidator(
        regex=r"([A-Za-z0-9]+[.-_])*[A-Za-z0-9]+@[A-Za-z0-9-]+(\.[A-Z|a-z]{2,})+",
        message="(username)@(domain_name).(top_level_domain)+",
    )
    email = models.CharField(
        validators=[email_regex], max_length=254, null=False, blank=False, unique=True
    )
    phone_regex = RegexValidator(
        regex=r"^\d{0,17}$", message="one to fifteen digits, without the plus symbol."
    )
    phone_number = models.CharField(
        validators=[phone_regex], max_length=17, null=True, blank=True, unique=True
    )
    whatsapp_number = models.CharField(max_length=15, null=True, blank=True)

    profile_pic_s3_key = models.CharField(
        max_length=500, blank=True, null=True, unique=True
    )
    # date_joined - is the created_date.
    updated_date = models.DateTimeField(
        auto_now=True, help_text="Last updated timestamp"
    )

    def __str__(self):
        return self.username

    class Meta:
        app_label = 'authentication'
