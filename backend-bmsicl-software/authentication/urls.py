from django.urls import path
from .views import login_view, forgot_password_view, reset_password
from .views import logout_view
from .views import team_list, team_create_api, team_update_api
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

    path('forgot-password/', forgot_password_view, name='forgotPassword'),

    path('reset-password/', reset_password, name='resetPassword'),

    path('team/', team_list, name='team_list'),
    path('team/create/', team_create_api, name='team_create_api'),
    path('team/<int:user_id>/update/', team_update_api, name='team_update_api'),
]
