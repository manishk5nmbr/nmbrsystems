from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models

from BMSICL.constants import Gender
from utility.file_storage import profile_pic_upload
from utility.models import BaseModel


class User(AbstractUser):

    gender = models.CharField(
        null=True, blank=True, max_length=3, choices=Gender.GENDER_TYPES, default=" "
    )
    profile_pic = models.ImageField(upload_to=profile_pic_upload, null=True, blank=True)

    email_regex = RegexValidator(
        regex=r"([A-Za-z0-9]+[.-_])*[A-Za-z0-9]+@[A-Za-z0-9-]+(\.[A-Z|a-z]{2,})+",
        message="(username)@(domain_name).(top_level_domain)+",
    )
    email = models.CharField(
        validators=[email_regex], max_length=254, null=False, blank=False, unique=True
    )

    password = models.CharField(
        help_text="Password for this user account",
        max_length=254,
        null=False,
        blank=False,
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

    class Role(models.TextChoices):
        SU = "SU", "Super User"
        ADMIN = "ADMIN", "Admin"
        EDITOR = "EDITOR", "Engineer"
        READER = "READER", "Reader"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.EDITOR,
    )
    can_access_gpms = models.BooleanField(default=True)
    can_access_reports = models.BooleanField(default=True)
    must_reset_password = models.BooleanField(default=False)

    # date_joined - is the created_date.
    updated_date = models.DateTimeField(
        auto_now=True, help_text="Last updated timestamp"
    )

    def __str__(self):
        return self.username

    class Meta:
        app_label = "authentication"


class UserAccess(BaseModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="access",
    )
    all_districts = models.BooleanField(default=False)
    can_view = models.BooleanField(default=True)
    can_add = models.BooleanField(default=False)
    can_edit = models.BooleanField(default=False)
    can_delete = models.BooleanField(default=False)
    edit_days = models.IntegerField(
        null=True,
        blank=True,
        help_text="Blank=always, 0=same calendar day, -1=cannot edit, N=N days after creation.",
    )
    delete_days = models.IntegerField(
        null=True,
        blank=True,
        help_text="Blank=always, 0=same calendar day, -1=cannot delete, N=N days after creation.",
    )
    modules = models.JSONField(default=list, blank=True)
    districts = models.ManyToManyField(
        "report_gen.District",
        blank=True,
        related_name="user_accesses",
    )

    class Meta:
        db_table = "auth_user_access"

    def __str__(self):
        return f"access:{self.user_id}"
