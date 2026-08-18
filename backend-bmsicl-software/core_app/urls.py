from django.urls import path
from django.contrib import admin
from django.urls import path, include
from django.contrib.auth.views import LoginView
from django.contrib.auth.views import LogoutView
from django.contrib.auth import views as auth_views


from core_app.features.gpms.masters.views import (
    assembly_segment_create_api,
    assembly_segment_list,
    block_create_api,
    block_list,
    contractor_create_api,
    contractor_list,
    department_create_api,
    department_list,
    district_create_api,
    district_list,
    district_update_api,
    district_work_create_api,
    district_work_list,
    district_work_update_api,
    main_category_create_api,
    main_category_list,
    work_name_create_api,
    work_name_list,
)
from core_app.features.gpms.projects.views import (
    project_create_api,
    project_detail_api,
    project_image_create_api,
    project_image_list,
    project_info_list,
    project_list,
    project_tracker_list,
    project_update_api,
)
from core_app.features.gpms.workflow.views import (
    administrative_approval_list,
    bill_create_api,
    bill_list,
    boq_item_list,
    dpr_detail_list,
    estimation_create_api,
    estimation_list,
    field_report_create_api,
    field_report_list,
    hindrance_register_create_api,
    hindrance_register_list,
    progress_update_list,
    work_order_list,
    work_start_create_api,
)

urlpatterns = [
    path("admin/", admin.site.urls),

    path('login/', LoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),

    path(
        "forgot-password/",
        auth_views.PasswordResetView.as_view(
            template_name="forgot_password.html"
        ),
        name="password_reset"
    ),

    path(
        "forgot-password/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="password_reset_done.html"
        ),
        name="password_reset_done"
    ),

    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="password_reset_confirm.html"
        ),
        name="password_reset_confirm"
    ),

    path(
        "reset/done/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="password_reset_complete.html"
        ),
        name="password_reset_complete"
    ),

    # Master data
    path("gpms/district-works/", district_work_list, name="district_work_list"),
    path("gpms/district-works/create/", district_work_create_api, name="district_work_create_api"),
    path(
        "gpms/district-works/<int:district_work_id>/update/",
        district_work_update_api,
        name="district_work_update_api",
    ),
    path("gpms/districts/", district_list, name="district_list"),
    path("gpms/districts/create/", district_create_api, name="district_create_api"),
    path("gpms/districts/<int:district_id>/update/", district_update_api, name="district_update_api"),
    path("gpms/assembly-segments/", assembly_segment_list, name="assembly_segment_list"),
    path(
        "gpms/assembly-segments/create/",
        assembly_segment_create_api,
        name="assembly_segment_create_api",
    ),
    path("gpms/blocks/", block_list, name="block_list"),
    path("gpms/blocks/create/", block_create_api, name="block_create_api"),
    path("gpms/main-categories/", main_category_list, name="main_category_list"),
    path("gpms/main-categories/create/", main_category_create_api, name="main_category_create_api"),
    path("gpms/work-names/", work_name_list, name="work_name_list"),
    path("gpms/work-names/create/", work_name_create_api, name="work_name_create_api"),
    path("gpms/contractors/", contractor_list, name="contractor_list"),
    path("gpms/contractors/create/", contractor_create_api, name="contractor_create_api"),
    path("gpms/departments/", department_list, name="department_list"),
    path("gpms/departments/create/", department_create_api, name="department_create_api"),
    # Projects
    path("gpms/projects/", project_list, name="project_list"),
    path("gpms/projects/info-list/", project_info_list, name="project_info_list"),
    path("gpms/projects/tracker/", project_tracker_list, name="project_tracker_list"),
    path("gpms/projects/create/", project_create_api, name="project_create_api"),
    path("gpms/projects/<int:project_id>/", project_detail_api, name="project_detail_api"),
    path("gpms/projects/<int:project_id>/update/", project_update_api, name="project_update_api"),
    path("gpms/project-images/", project_image_list, name="project_image_list"),
    path("gpms/project-images/create/", project_image_create_api, name="project_image_create_api"),
    # Workflow
    path("gpms/estimations/", estimation_list, name="estimation_list"),
    path("gpms/estimations/create/", estimation_create_api, name="estimation_create_api"),
    path(
        "gpms/administrative-approvals/",
        administrative_approval_list,
        name="administrative_approval_list",
    ),
    path("gpms/dpr-details/", dpr_detail_list, name="dpr_detail_list"),
    path("gpms/work-orders/", work_order_list, name="work_order_list"),
    path("gpms/work-start-details/create/", work_start_create_api, name="work_start_create_api"),
    path("gpms/boq-items/", boq_item_list, name="boq_item_list"),
    path("gpms/progress-updates/", progress_update_list, name="progress_update_list"),
    path("gpms/bills/", bill_list, name="bill_list"),
    path("gpms/bills/create/", bill_create_api, name="bill_create_api"),
    path("gpms/field-reports/", field_report_list, name="field_report_list"),
    path("gpms/field-reports/create/", field_report_create_api, name="field_report_create_api"),
    path("gpms/hindrance-registers/", hindrance_register_list, name="hindrance_register_list"),
    path(
        "gpms/hindrance-registers/create/",
        hindrance_register_create_api,
        name="hindrance_register_create_api",
    ),
]
