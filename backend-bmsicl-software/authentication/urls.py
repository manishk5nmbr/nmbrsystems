from django.urls import path
from .views import (
    change_password_view,
    forgot_password_view,
    login_view,
    logout_view,
    profile_update_view,
    reset_password,
    session_view,
    version_view,
    access_catalog,
    access_update,
    team_create_api,
    team_list,
    team_remove_api,
    team_update_api,
)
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
    path('profile/', profile_update_view, name='profile_update'),
    path('session/', session_view, name='session'),
    path('version/', version_view, name='version'),
    path('change-password/', change_password_view, name='change_password'),

    path('team/', team_list, name='team_list'),
    path('team/create/', team_create_api, name='team_create_api'),
    path('team/<int:user_id>/update/', team_update_api, name='team_update_api'),
    path('team/<int:user_id>/remove/', team_remove_api, name='team_remove_api'),
    path('access/', access_catalog, name='access_catalog'),
    path('access/<int:user_id>/', access_update, name='access_update'),
]
