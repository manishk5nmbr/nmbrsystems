from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth import authenticate, login

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from requests import Response

from .models import *
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.contrib.auth.hashers import make_password

def login_view(request):
    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None:
            login(request, user)
            return redirect("core_app:project_list")

        messages.error(request, "Invalid username or password.")

    return render(request, "login.html")

def resetPassword_view(request):
    emailToken = request.data.get('token')
    new_password = request.data.get('new_password')
    confirm_password =request.data.get('confirm_password')

    if(new_password != confirm_password):
        messages.error(request,"Passwords do not match")

    try:
        user = User.objects.get(email=emailToken)
        user.password = make_password(new_password)
        user.save()

        return Response({
            "message": "Password reset successfully"
        })

    except User.DoesNotExist:
        return Response({
            "message": "User not found"
        }, status=404)

def logout_view(request):
    logout(request)
    return redirect('login')

@login_required
def projects(request):
    return render(request, "login.html")