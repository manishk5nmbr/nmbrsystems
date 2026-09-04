from django.contrib import admin
from django.urls import include, path
from rest_framework_simplejwt.authentication import JWTAuthentication

from BMSICL.constants import ENVIRONMENTS

# from rest_framework_jwt.views import obtain_jwt_token, refresh_jwt_token

# from django.views.static import serve

base_prefix = "api"

from django.conf import settings
from drf_yasg import openapi
from drf_yasg.views import get_schema_view

# Core Django URL's
urlpatterns = [
    # the below order is necessary to direct child urls to custom admin service
    # path(
    #     r"{}/admin/custom/".format(base_prefix),
    #     include("admin_service.urls", namespace="admin_service"),
    # ),
    path(r"{}/admin/".format(base_prefix), admin.site.urls),
    path(r"{}/health/".format(base_prefix), include("health_check.urls")),
]

# App based URL's
urlpatterns += [
    path(
        r"{}/app/core-app-urls/".format(base_prefix),
        include(("core_app.urls", "core_app"), namespace="core_app"),
    ),
    # path(
    #     r"{}/whatsapp-service/".format(base_prefix),
    #     include("whatsapp_service.urls", namespace="whatsapp"),
    # ),
    path(
        r"{}/oauth/".format(base_prefix),
        include("authentication.urls", namespace="authentication"),
    ),
    path(
        r"{}/app/report-gen/".format(base_prefix),
        include(("report_gen.urls", "report_gen"), namespace="report_gen"),
    ),
    # path(r"{}/public/".format(base_prefix), include("public.urls", namespace="public")),
]

if settings.DEBUG and settings.ACTIVE_ENVIRONMENT == ENVIRONMENTS.DEV:
    import debug_toolbar

    """
    Swagger
    Recommended to keep the apis secure and invisible in Production
    """
    schema_view = get_schema_view(
        info=openapi.Info(
            title="BMSICL API Docs",
            default_version="v1",
            description="BMSICL API Docs",
            terms_of_service="https://www.BMSICL",
            contact=openapi.Contact(email="xxxx@BMSICL"),
            license=openapi.License(name="BMSICL Copyright"),
        ),
        public=True,
    )
    urlpatterns += [
        path(r"{}/__debug__/".format(base_prefix), include(debug_toolbar.urls)),
        path(
            r"{}/swagger/".format(base_prefix),
            schema_view.with_ui("swagger", cache_timeout=0),
            name="schema-swagger-ui",
        ),
    ]

from django.conf.urls.static import static

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
