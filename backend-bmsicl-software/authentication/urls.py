from django.urls import path
from .views import login_view, resetPassword_view
from .views import logout_view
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
    path("login/", login_view, name="login"),
    path('logout/', logout_view, name='logout'),
    path('resetPassword/', resetPassword_view, name='resetPassword'),
]
