from django.contrib import admin
from django.contrib.admin import SimpleListFilter
from django.utils.translation import gettext_lazy as _
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.contrib.auth.models import Group
from .models import User, UserAccess


# Custom form for editing existing users
class AdminChangeForm(UserChangeForm):
    class Meta:
        model = User
        fields = "__all__"

# Custom form for creating new users
class AdminUserCreationForm(UserCreationForm):
    class Meta:
        model = User
        fields = ("username", "email", "phone_number", "first_name", "last_name")


# Optional filter for "Referred By" values
class ReferredByValueFilter(SimpleListFilter):
    title = _("Referred By")
    parameter_name = "referred_by"

    def lookups(self, request, model_admin):
        return [
            ("has_value", _("Has Value")),
            ("no_value", _("No Value")),
        ]

    def queryset(self, request, queryset):
        if self.value() == "has_value":
            return queryset.filter(referred_by__isnull=False)
        if self.value() == "no_value":
            return queryset.filter(referred_by__isnull=True)
        return queryset


# Main User Admin Configuration
@admin.register(User)
class UserAdmin(BaseUserAdmin):
    add_form = AdminUserCreationForm
    form = AdminChangeForm
    model = User

    list_display = [
        "id",
        "username",
        "email",
        "first_name",
        "last_name",
        "gender",
        "phone_number",
        "role",
        "is_active",
        "is_staff",
        "is_superuser",
        "groups_list",
        "date_joined",
        "updated_date",
    ]

    list_filter = [
        "is_active",
        "is_staff",
        "is_superuser",
        "gender",
        "date_joined",
        "updated_date",
    ]

    search_fields = ["id", "username", "email", "phone_number", "first_name", "last_name"]
    readonly_fields = ["updated_date"]

    fieldsets = (
        (None, {"fields": ("username", "email", "password")}),
        ("Personal Info", {"fields": ("first_name", "last_name", "phone_number", "gender")}),
        (
            "Access",
            {
                "fields": (
                    "role",
                    "can_access_gpms",
                    "can_access_reports",
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Important Dates", {"fields": ("last_login", "date_joined", "updated_date")}),
    )

    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("username", "email", "phone_number", "password1", "password2", "is_active", "is_staff"),
        }),
    )

    ordering = ["-date_joined"]

    def groups_list(self, obj):
        """Display user's groups as comma-separated string"""
        return ", ".join([group.name for group in obj.groups.all()])
    groups_list.short_description = "Groups"

    # Auto-set is_staff=True for new users created from admin
    def save_model(self, request, obj, form, change):
        if not change:  # new user creation
            obj.is_staff = True  # allow admin login
        obj.save()


# Unregister and re-register Group admin (avoid AlreadyRegistered error)
try:
    admin.site.unregister(Group)
except admin.sites.NotRegistered:
    pass

@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    """Custom admin for Groups"""
    list_display = ["name"]
    search_fields = ["name"]

@admin.register(UserAccess)
class UserAccessAdmin(admin.ModelAdmin):
    list_display = ["user", "can_add", "can_edit", "can_delete", "all_districts"]
    filter_horizontal = ["districts"]


admin.site.site_header = "BMSICL Administration"
admin.site.site_title = "BMSICL"
admin.site.index_title = "Welcome to BMSICL Administration"