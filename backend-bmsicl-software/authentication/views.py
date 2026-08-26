from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import authenticate, login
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
from core_app.features.gpms.utils.view_helpers import (
    method_not_allowed,
    parse_bool,
    parse_request_body,
    serialize_datetime,
)

@csrf_exempt
def login_view(request):
    if request.method != "POST":
        return JsonResponse({"message": "Invalid request method"}, status=405)

    body = parse_request_body(request) or {}
    email = body.get("email")
    password = body.get("password")

    if not email or not password:
        return JsonResponse({"message": "Email and password are required"}, status=400)

    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"message": "Invalid email or password"}, status=400)

    if settings.ACTIVE_ENVIRONMENT == ENVIRONMENTS.DEV:
        # DEV-only convenience: skip password verification.
        authenticated_user = user
    else:
        authenticated_user = authenticate(request, username=user.username, password=password)
        if authenticated_user is None:
            return JsonResponse({"message": "Invalid email or password"}, status=400)

    login(request, authenticated_user)

    return JsonResponse({
        "user": {
            "id": authenticated_user.id,
            "username": authenticated_user.username,
            "email": authenticated_user.email,
            "full_name": authenticated_user.get_full_name(),
            "role": authenticated_user.role,
        }
    })

User = get_user_model()

@csrf_exempt
def forgot_password_view(request):
    body = parse_request_body(request) or {}
    email = body.get("email")

    if not email:
        return JsonResponse({"message": "Email is required"}, status=400)

    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"message": "User not found"}, status=404)

    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)

    reset_link = f"{settings.DOMAIN}/reset-password?uid={uid}&token={token}"

    send_mail(
        subject="Reset Your Password",
        message=f"Click this link to reset your password:\n\n{reset_link}",
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
    )

    return JsonResponse({"message": "Password reset link sent to your email"}, status=200)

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

    user.set_password(new_password)
    user.save()

    return JsonResponse({"message": "Password reset successfully"}, status=200)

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
        "role": user.role,
        "is_active": user.is_active,
        "date_joined": serialize_datetime(user.date_joined),
    }


@csrf_exempt
@require_GET
def team_list(request):
    members = User.objects.all().order_by("username")
    return JsonResponse({"results": [_serialize_team_member(m) for m in members]})


@login_required
@csrf_exempt
def team_create_api(request):
    if request.method != "POST":
        return method_not_allowed()

    body = parse_request_body(request) or {}
    username = (body.get("username") or "").strip()
    email = (body.get("email") or "").strip()
    password = body.get("password")
    full_name = (body.get("full_name") or "").strip()
    role = body.get("role")

    if not username or not email or not password:
        return JsonResponse({"message": "Username, email and password are required"}, status=400)

    if role not in User.Role.values:
        return JsonResponse(
            {"message": "Role must be one of: {}".format(", ".join(User.Role.values))}, status=400
        )

    if User.objects.filter(username=username).exists():
        return JsonResponse({"message": "Username already exists"}, status=400)

    if User.objects.filter(email=email).exists():
        return JsonResponse({"message": "Email already exists"}, status=400)

    first_name, _, last_name = full_name.partition(" ")

    member = User.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        role=role,
    )

    return JsonResponse({"user": _serialize_team_member(member)}, status=201)


@login_required
@csrf_exempt
def team_update_api(request, user_id):
    if request.method != "POST":
        return method_not_allowed()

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

    member.save()
    return JsonResponse({"user": _serialize_team_member(member)})