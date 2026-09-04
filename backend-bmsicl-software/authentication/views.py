from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import authenticate, login
from django.template.loader import render_to_string
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from BMSICL.constants import ENVIRONMENTS

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User

from .models import *
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.contrib.auth.hashers import make_password
from django.http import JsonResponse
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_decode
from django.contrib.auth.tokens import default_token_generator
from django.db.models import Q, ProtectedError
from core_app.features.gpms.utils.view_helpers import (
    method_not_allowed,
    parse_bool,
    parse_request_body,
    serialize_datetime,
)
from django.utils import timezone

User = get_user_model()
_MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"
_MIN_PASSWORD_LENGTH = 8


def _split_full_name(full_name):
    full_name = (full_name or "").strip()
    first_name, _, last_name = full_name.partition(" ")
    return first_name, last_name.strip()


def _auth_user_payload(user):
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "full_name": user.get_full_name(),
        "first_name": user.first_name,
        "last_name": user.last_name,
        "role": user.role,
        "can_access_gpms": user.can_access_gpms,
        "can_access_reports": user.can_access_reports,
        "must_reset_password": user.must_reset_password,
    }

def _send_user_email(subject, message, recipient, html_email_content):
    if not settings.EMAIL_HOST_PASSWORD:
        print(f"[email fallback] to={recipient}\n{subject}\n{message}")
        return True
    try:

        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[recipient],
            html_message=html_email_content,
            fail_silently=False,
        )
        return True
    except Exception as exc:
        print(f"[email fallback] to={recipient} error={exc}\n{subject}\n{message}")
        return False


def _require_admin(request):
    if not request.user.is_authenticated:
        return JsonResponse({"message": "Authentication required"}, status=401)
    if getattr(request.user, "role", None) != User.Role.ADMIN and not request.user.is_superuser:
        return JsonResponse({"message": "Admin access required"}, status=403)
    return None


def _is_local_login():
    return settings.DEBUG and settings.ACTIVE_ENVIRONMENT == ENVIRONMENTS.DEV


@csrf_exempt
def login_view(request):
    if request.method != "POST":
        return JsonResponse({"message": "Invalid request method"}, status=405)

    body = parse_request_body(request) or {}
    email = (body.get("email") or "").strip()
    password = body.get("password") or ""
    is_local = _is_local_login()

    if not email:
        return JsonResponse({"message": "Email is required"}, status=400)

    if not is_local and not password:
        return JsonResponse({"message": "Email and password are required"}, status=400)

    user = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).first()
    if user is None:
        return JsonResponse({"message": "Invalid email or password"}, status=400)

    if is_local:
        authenticated_user = user
    else:
        authenticated_user = authenticate(
            request, username=user.username, password=password
        )
        if authenticated_user is None:
            return JsonResponse({"message": "Invalid email or password"}, status=400)

    login(request, authenticated_user, backend=_MODEL_BACKEND)

    return JsonResponse({"user": _auth_user_payload(authenticated_user)})

def _email_reset_password_template(user, reset_url):
    html_email_content = render_to_string(
        "emails/reset_password_email_template.html",
        {
            "user": user,
            "reset_url": reset_url,
            "year": timezone.now().year,
        }
    )
    return html_email_content


def _email_account_created_template(user, login_url):
    return render_to_string(
        "emails/account_created_email_template.html",
        {
            "user": user,
            "login_url": login_url,
            "year": timezone.now().year,
        },
    )

@csrf_exempt
def forgot_password_view(request):
    if request.method != "POST":
        return method_not_allowed()

    body = parse_request_body(request) or {}
    email = (body.get("email") or "").strip()
    if not email:
        return JsonResponse({"message": "Email is required"}, status=400)

    user = User.objects.filter(email__iexact=email).first()
    if user:
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        reset_link = f"{settings.DOMAIN}/reset-password?uid={uid}&token={token}"
        email_content = _email_reset_password_template(user, reset_link)
        _send_user_email(
            "Reset your BMSICL password",
            "Click the link below to reset your password.\n\n",
            user.email,
            email_content,
        )

    return JsonResponse(
        {
            "message": "Password reset email sent successfully. Please check your registered email inbox for the password reset link."},
        status=200,
    )

@csrf_exempt
def reset_password(request):
    body = parse_request_body(request) or {}
    uid = body.get("uid")
    token = body.get("token")
    new_password = body.get("password")

    if not uid or not token or not new_password:
        return JsonResponse({"message": "All fields are required"}, status=400)

    try:
        user_id = urlsafe_base64_decode(uid).decode()
        user = User.objects.get(pk=user_id)
    except (ValueError, TypeError, OverflowError, User.DoesNotExist):
        return JsonResponse({"message": "Invalid reset link"}, status=400)

    if not default_token_generator.check_token(user, token):
        return JsonResponse({"message": "Invalid or expired reset link"}, status=400)

    if len(new_password) < _MIN_PASSWORD_LENGTH:
        return JsonResponse(
            {"message": f"Password must be at least {_MIN_PASSWORD_LENGTH} characters"},
            status=400,
        )

    user.set_password(new_password)
    user.must_reset_password = False
    user.save()

    return JsonResponse({"message": "Password reset successfully"}, status=200)

@login_required
@csrf_exempt
def profile_update_view(request):
    if request.method != "POST":
        return method_not_allowed()
    if not request.user.is_authenticated:
        return JsonResponse({"message": "Authentication required"}, status=401)

    body = parse_request_body(request) or {}
    full_name = (body.get("full_name") or "").strip()
    if not full_name:
        return JsonResponse({"message": "Name is required"}, status=400)

    first_name, last_name = _split_full_name(full_name)
    request.user.first_name = first_name
    request.user.last_name = last_name
    request.user.save(update_fields=["first_name", "last_name", "updated_date"])
    return JsonResponse({"user": _auth_user_payload(request.user)})


@login_required
@csrf_exempt
def change_password_view(request):
    if request.method != "POST":
        return method_not_allowed()
    if not request.user.is_authenticated:
        return JsonResponse({"message": "Authentication required"}, status=401)

    body = parse_request_body(request) or {}
    new_password = body.get("new_password") or ""

    if not new_password:
        return JsonResponse({"message": "New password is required"}, status=400)
    if len(new_password) < _MIN_PASSWORD_LENGTH:
        return JsonResponse(
            {"message": f"Password must be at least {_MIN_PASSWORD_LENGTH} characters"},
            status=400,
        )

    request.user.set_password(new_password)
    request.user.must_reset_password = False
    request.user.save(update_fields=["password", "must_reset_password", "updated_date"])
    login(request, request.user, backend=_MODEL_BACKEND)
    return JsonResponse(
        {
            "message": "Password updated",
            "user": _auth_user_payload(request.user),
        }
    )


@csrf_exempt
def logout_view(request):
    if request.method != "POST":
        return JsonResponse({"message": "Invalid request method"}, status=405)

    logout(request)
    return JsonResponse({"message": "Logged out"})

@login_required
def projects(request):
    return render(request, "login.html")


def _serialize_team_member(user):
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "full_name": user.get_full_name(),
        "first_name": user.first_name,
        "last_name": user.last_name,
        "phone_number": user.phone_number or "",
        "role": user.role,
        "can_access_gpms": user.can_access_gpms,
        "can_access_reports": user.can_access_reports,
        "is_active": user.is_active,
        "must_reset_password": user.must_reset_password,
        "date_joined": serialize_datetime(user.date_joined),
        "last_login": serialize_datetime(user.last_login),
    }


@login_required
@csrf_exempt
@require_GET
def team_list(request):
    denied = _require_admin(request)
    if denied:
        return denied
    members = User.objects.filter(is_active=True).order_by("username")
    return JsonResponse({"results": [_serialize_team_member(m) for m in members]})


@login_required
@csrf_exempt
def team_create_api(request):
    if request.method != "POST":
        return method_not_allowed()
    denied = _require_admin(request)
    if denied:
        return denied

    body = parse_request_body(request) or {}
    email = (body.get("email") or "").strip()
    password = body.get("password")
    full_name = (body.get("full_name") or "").strip()
    role = body.get("role") or User.Role.EDITOR
    can_access_gpms = parse_bool(body.get("can_access_gpms"), default=True)
    can_access_reports = parse_bool(body.get("can_access_reports"), default=True)
    username = (body.get("username") or (email.split("@")[0] if email else "")).strip()

    if not email:
        return JsonResponse({"message": "Email is required"}, status=400)

    if role not in User.Role.values:
        return JsonResponse(
            {"message": "Role must be one of: {}".format(", ".join(User.Role.values))}, status=400
        )

    member = User.objects.filter(email__iexact=email).first()
    if member:
        member.role = role
        member.can_access_gpms = can_access_gpms
        member.can_access_reports = can_access_reports
        if full_name:
            first_name, _, last_name = full_name.partition(" ")
            member.first_name = first_name
            member.last_name = last_name
        member.save()
        return JsonResponse({"user": _serialize_team_member(member)})

    if not password:
        return JsonResponse(
            {
                "message": "Set a temporary password for first-time login."
            },
            status=400,
        )
    if len(password) < _MIN_PASSWORD_LENGTH:
        return JsonResponse(
            {"message": f"Password must be at least {_MIN_PASSWORD_LENGTH} characters"},
            status=400,
        )

    if not username:
        return JsonResponse({"message": "Username is required"}, status=400)

    if User.objects.filter(username=username).exists():
        username = f"{username}.{User.objects.count() + 1}"

    first_name, _, last_name = full_name.partition(" ")
    member = User.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        role=role,
        can_access_gpms=can_access_gpms,
        can_access_reports=can_access_reports,
        must_reset_password=True,
    )
    login_url = f"{settings.DOMAIN}/login"
    _send_user_email(
        "Your BMSICL Reports account",
        "An account was created for this email.\n\n"
        f"Sign in at {login_url} with the temporary password given by your administrator.\n"
        "You will be asked to choose a new password after signing in.\n",
        member.email,
        _email_account_created_template(member, login_url),
    )

    return JsonResponse({"user": _serialize_team_member(member)}, status=201)


@login_required
@csrf_exempt
def team_update_api(request, user_id):
    if request.method != "POST":
        return method_not_allowed()
    denied = _require_admin(request)
    if denied:
        return denied

    member = get_object_or_404(User, pk=user_id)
    body = parse_request_body(request) or {}

    if "role" in body:
        if body["role"] not in User.Role.values:
            return JsonResponse(
                {"message": "Role must be one of: {}".format(", ".join(User.Role.values))}, status=400
            )
        member.role = body["role"]

    if "is_active" in body:
        member.is_active = parse_bool(body["is_active"], default=member.is_active)

    if "can_access_gpms" in body:
        member.can_access_gpms = parse_bool(body["can_access_gpms"], default=member.can_access_gpms)

    if "can_access_reports" in body:
        member.can_access_reports = parse_bool(
            body["can_access_reports"], default=member.can_access_reports
        )

    member.save()
    return JsonResponse({"user": _serialize_team_member(member)})


def _is_admin_member(user):
    return getattr(user, "role", None) == User.Role.ADMIN or getattr(user, "is_superuser", False)


@login_required
@csrf_exempt
def team_remove_api(request, user_id):
    if request.method != "POST":
        return method_not_allowed()
    denied = _require_admin(request)
    if denied:
        return denied

    member = get_object_or_404(User, pk=user_id, is_active=True)
    if member.id == request.user.id:
        return JsonResponse({"message": "You cannot remove your own account."}, status=400)
    if _is_admin_member(member):
        other_admins = (
            User.objects.filter(is_active=True)
            .exclude(pk=member.pk)
            .filter(Q(role=User.Role.ADMIN) | Q(is_superuser=True))
            .exists()
        )
        if not other_admins:
            return JsonResponse(
                {"message": "Keep at least one admin on the team."},
                status=400,
            )

    try:
        member.delete()
    except ProtectedError:
        member.is_active = False
        member.can_access_gpms = False
        member.can_access_reports = False
        member.save(update_fields=["is_active", "can_access_gpms", "can_access_reports", "updated_date"])
    return JsonResponse({"ok": True})