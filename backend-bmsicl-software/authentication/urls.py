from django.urls import path

from .apps import app_name

app_name = app_name
urlpatterns = [
    # path(r"login/", LoginView.as_view(), name="LoginView"),
    # path(r"verifyOTP/", OTPView.as_view(), name="OTPView"),
    # path(
    #     r"register-new-user/",
    #     RegisterNewUserDetails.as_view(),
    #     name="RegisterNewUserDetails",
    # ),
]
