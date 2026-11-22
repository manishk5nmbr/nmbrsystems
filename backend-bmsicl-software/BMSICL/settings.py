# fmt: off

import os

from decouple import Csv, config

from .configs.admin_ordering import ADMIN_REORDER
from .constants import ENVIRONMENTS

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# print(f"Admin Module Size - {len(ADMIN_REORDER)}")
ACTIVE_ENVIRONMENT = config("environment", default="DEV", cast=str)

# Build paths inside the project like this: os.path.join(BASE_DIR, ...)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE_DIRS = [BASE_DIR + "/BMSICL/fixtures/"]
PROFILE_LOG_BASE = str(BASE_DIR) + "/logs_profiling/"
# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/2.2/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = "f13cgz^ha9j1pde^gk45q3tm+4cv&=%r#%$_i%fdu9i^x05czb"
SERVER_SECRET_TOKEN = config("secret_token", cast=str)
AES_KEY = config("aes_key", cast=str)
IAT_THRESHOLD = config("iat_threshold", cast=int)
ADMIN_USER_NAME = config("admin.username", cast=str)
ADMIN_PASSWORD = config("admin.password", cast=str)

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = config("debug", cast=bool)
print("\n\nDEBUG value - " + str(DEBUG))

"""
# on which the whole website (nginx) is hosted post deployment.
"""
DOMAIN = config("domain", cast=str)
print("DOMAIN - " + str(DOMAIN))
if DOMAIN.endswith("/"):
    raise RuntimeError("Domain must not end with /")

DOMAIN_SUFFIX = config("domain_suffix", cast=str)

"""
Allowed Hosts is used to provide network access to access django admin.
Error if not added -> Invalid HTTP_HOST header: '127.0.0.1:3001'. You may need to add '127.0.0.1' to ALLOWED_HOSTS.
"""
ALLOWED_HOSTS = config("allowed_hosts", cast=Csv())
print("ALLOWED_HOSTS - " + str(ALLOWED_HOSTS))

"""
Allowed Origins specify which hosts from UI can make requests to BMSICL.
They should be exact with port number specification.
"""
ALLOWED_ORIGINS = config("allowed_origins", cast=Csv())
print("ALLOWED_ORIGINS - " + str(ALLOWED_ORIGINS))

# Below code was present before introducing subdomains/domains
# CORS_ALLOWED_ORIGINS = config("allowed_origins", cast=Csv())
# print("CORS_ALLOWED_ORIGINS - " + str(CORS_ALLOWED_ORIGINS))
#
# CSRF_TRUSTED_ORIGINS = config("csrf_trusted_origins", cast=Csv())
# print("CSRF_TRUSTED_ORIGINS - " + str(CSRF_TRUSTED_ORIGINS))

CSRF_TRUSTED_ORIGINS = list(
    dict.fromkeys(
        [
            "http://localhost:3001",
            "http://127.0.0.1:3001",
            "http://localhost:4200",
            "http://127.0.0.1:4200",
            DOMAIN,
            *ALLOWED_ORIGINS,
        ]
    )
)
print("CSRF_TRUSTED_ORIGINS - " + str(CSRF_TRUSTED_ORIGINS))

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True

# After introducing subdomains/domains
CORS_ALLOW_ALL_ORIGINS = True
CORS_ALLOW_CREDENTIALS = True

# Application definition
INSTALLED_APPS = [
    # --- Default Django Apps.
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # --- API and Django Supporting Apps
    "rest_framework",
    "drf_yasg",
    "sslserver",  # TODO - clean it.
    "rest_framework.authtoken",
    "corsheaders",
    "django_extensions",
    "admin_reorder",
    # --- Health Check - Refer https://github.com/KristianOellegaard/django-health-check
    "health_check",  # required
    "health_check.db",  # stock Django health checkers
    "health_check.cache",
    "health_check.storage",
    "health_check.contrib.migrations",
    "health_check.contrib.celery",  # requires celery
    "health_check.contrib.celery_ping",  # requires celery
    "health_check.contrib.psutil",  # disk and memory utilization; requires psutil
    # "health_check.contrib.s3boto3_storage",  # requires boto3 and S3BotoStorage BMSICL
    # "health_check.contrib.rabbitmq",  # requires RabbitMQ broker
    "health_check.contrib.redis",  # requires Redis broker
    # ---- Celery Support Apps
    "django_celery_beat",
    # ---- Custom Apps
    "utility",
    "authentication",
    "core_app",
    "egress_services",
    "report_gen",
]

MIDDLEWARE = [
    # "BMSICL.middleware.white_labeling.CustomDomainChecker",
    "corsheaders.middleware.CorsMiddleware",
    # "BMSICL.middleware.refresh_token_check_middleware.IatCheckMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "report_gen.middleware.CurrentUserMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "admin_reorder.middleware.ModelAdminReorder",
    # To Help Serve Angular
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "spa.middleware.SPAMiddleware",
]

ROOT_URLCONF = "BMSICL.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [os.path.join(BASE_DIR, "core_app", "templates")],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "BMSICL.wsgi.application"

# Database
# https://docs.djangoproject.com/en/2.2/ref/settings/#databases
print("Database Host - {}".format(config("db.host", cast=str)))
print("Database Name - {}".format(config("db.name", cast=str)))
print("Database Schema - {}".format(config("db.schema_name", cast=str)))
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql_psycopg2",
        "OPTIONS": {"options": f"-c search_path={config('db.schema_name', cast=str)}"},
        "NAME": config("db.name", cast=str),
        "USER": config("db.user", cast=str),
        "PASSWORD": config("db.password", cast=str),
        "HOST": config("db.host", cast=str),
        "PORT": config("db.port", cast=str),
    }
}
DB_READ_ONLY = config("db.readonly", cast=bool)
# DATABASE_ROUTERS = ["BMSICL.configs.db_router.ReadOnlyRouter"]    # enable in future when db has to be migrated

if DEBUG and ACTIVE_ENVIRONMENT == ENVIRONMENTS.DEV:
    SWAGGER_SETTINGS = {
        "USE_SESSION_AUTH": False,
        "SECURITY_DEFINITIONS": {
            "Bearer": {"type": "apiKey", "name": "Authorization", "in": "header"}
        },
    }

    INSTALLED_APPS += [
        "debug_toolbar",
        "rest_framework_swagger",
    ]
    MIDDLEWARE += ["debug_toolbar.middleware.DebugToolbarMiddleware"]

    DEBUG_TOOLBAR_CONFIG = {
        "SHOW_TOOLBAR_CALLBACK": lambda request: True,
        "IS_RUNNING_TESTS": False,
    }

    # Database panel settings
    DEBUG_TOOLBAR_PANELS = [
        "debug_toolbar.panels.versions.VersionsPanel",
        "debug_toolbar.panels.timer.TimerPanel",
        "debug_toolbar.panels.settings.SettingsPanel",
        "debug_toolbar.panels.headers.HeadersPanel",
        "debug_toolbar.panels.request.RequestPanel",
        "debug_toolbar.panels.sql.SQLPanel",
        "debug_toolbar.panels.staticfiles.StaticFilesPanel",
        "debug_toolbar.panels.templates.TemplatesPanel",
        "debug_toolbar.panels.cache.CachePanel",
        "debug_toolbar.panels.signals.SignalsPanel",
        "debug_toolbar.panels.logging.LoggingPanel",
        "debug_toolbar.panels.redirects.RedirectsPanel",
    ]

# Password validation
# https://docs.djangoproject.com/en/2.2/ref/settings/#auth-password-validators
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

REST_FRAMEWORK = {
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.FormParser",
        "rest_framework.parsers.MultiPartParser",
    ],
    "DEFAULT_PERMISSIONS_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "utility.csrf_exempt_session_auth.CsrfExemptSessionAuthentication",
    ],
    "EXCEPTION_HANDLER": "utility.exception_handler.custom_exception_handler",
}

import datetime

EXPIRATION_TIME_DAYS = 90

JWT_AUTH = {
    "JWT_ALLOW_REFRESH": True,
    "JWT_EXPIRATION_DELTA": datetime.timedelta(days=EXPIRATION_TIME_DAYS),
}
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": datetime.timedelta(days=EXPIRATION_TIME_DAYS),
    "REFRESH_TOKEN_LIFETIME": datetime.timedelta(days=EXPIRATION_TIME_DAYS),
}

AUTH_USER_MODEL = "authentication.User"

# Internationalization
# https://docs.djangoproject.com/en/2.2/topics/i18n/

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"  # ie all datetimes in our database will be stored with +5:30 appended, ie. the datetime is IST specific.
USE_I18N = True
USE_L10N = True
USE_TZ = True

# ANGULAR_APP_DIR = environments.get_value('ANGULAR_APP_DIR')

# --------- Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/2.2/howto/static-files/
STATIC_URL = config("static_url", cast=str)
STATIC_ROOT = os.path.join(BASE_DIR, config("static_root", cast=str))
# STATICFILES_STORAGE = 'spa.storage.SPAStaticFilesStorage'
STATICFILES_DIRS = [
    os.path.join(BASE_DIR, "static"),
]


def _resolve_media_root():
    raw = (config("media_root", default="BMSICL_Media", cast=str) or "").strip()
    if not raw:
        raw = "BMSICL_Media"
    if os.path.isabs(raw):
        return os.path.normpath(raw)
    return os.path.normpath(os.path.join(BASE_DIR, raw))


MEDIA_URL = config("media_url", default="/media/", cast=str) or "/media/"
if not MEDIA_URL.startswith("/"):
    MEDIA_URL = "/" + MEDIA_URL
if not MEDIA_URL.endswith("/"):
    MEDIA_URL += "/"
MEDIA_ROOT = _resolve_media_root()
print("MEDIA_ROOT - " + MEDIA_ROOT)

# --------- Celery Related
CELERY_TIMEZONE = "Asia/Kolkata"
CELERY_BROKER_URL = "redis://localhost:6379"
REDIS_URL = CELERY_BROKER_URL  # required for health-check
CELERY_RESULT_BACKEND = "redis://localhost:6379"
CELERY_ENABLE_UTC = False
CELERY_TIMEZONE = TIME_ZONE
# CELERY_ACCEPT_CONTENT = ['application/json']
# CELERY_RESULT_SERIALIZER = 'json'
# CELERY_TASK_SERIALIZER = 'json'


# --------- Email
EMAIL_SERVICE = config("email.enabled.service", default="brevo", cast=str)
print("EMAIL SERVICE - " + EMAIL_SERVICE)

EMAIL_HOST = config("SMTP_HOST", default="", cast=str) or config(
    f"email.{EMAIL_SERVICE}.host", default="localhost", cast=str
)
EMAIL_PORT = config("SMTP_PORT", default=0, cast=int) or config(
    f"email.{EMAIL_SERVICE}.port", default=587, cast=int
)
EMAIL_HOST_USER = config("SMTP_USER", default="", cast=str) or config(
    f"email.{EMAIL_SERVICE}.id", default="", cast=str
)
EMAIL_HOST_PASSWORD = config("SMTP_PASS", default="", cast=str) or config(
    f"email.{EMAIL_SERVICE}.password", default="", cast=str
)
_from_email = config("OTP_FROM_EMAIL", default="", cast=str) or config(
    f"email.{EMAIL_SERVICE}.from", default="", cast=str
)
if _from_email and "<" in _from_email and " <" not in _from_email:
    _from_email = _from_email.replace("<", " <", 1)
EMAIL_FROM = _from_email
DEFAULT_FROM_EMAIL = _from_email
print("EMAIL HOST - " + str(EMAIL_HOST))

EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_USE_TLS = True
EMAIL_USE_SSL = False
EMAIL_ADMINS = config("email.admins", cast=Csv())
# --------- Slack
SLACK_TOKEN = config("slack.token", cast=str)

# --------- Logging
from utility.logging.logging import LogProject

log = LogProject.init_logger("BMSICL")

# UI_MSG = "🚀 Important Update! We've upgraded our servers on March 24, 2025, at 9:00 AM IST to enhance performance and security. If you experience any issues, please try logging out and back in. 🚀 Thank you for your patience! 💙"
UI_MSG = None
UI_VERSION = config("ui_version", default="1.0.0", cast=str)

FILEBASE_STORAGE = {
    'AWS_ACCESS_KEY_ID': config('AWS_ACCESS_KEY_ID', cast=str),
    'AWS_SECRET_ACCESS_KEY': config('AWS_SECRET_ACCESS_KEY', cast=str),
    'AWS_STORAGE_BUCKET_NAME': config('AWS_STORAGE_BUCKET_NAME', cast=str),
    'AWS_S3_ENDPOINT_URL': config('AWS_S3_ENDPOINT_URL', cast=str),
    'AWS_DEFAULT_REGION': config('AWS_DEFAULT_REGION', 'us-east-1', cast=str),
}


ADMIN_APPROVAL_DASHBOARD = {
    "PROJECT_MODEL": "your_app.Project",
    "AA_MODEL": "your_app.AdministrativeApproval",
    "AGREEMENT_MODEL": "your_app.Agreement",

    "REVISED_AA_MODEL": "your_app.RevisedAdministrativeApproval",

    "PROJECT_NAME_FIELD": "name",

    "PROJECT_SCHEME_ID_FIELD": "scheme_id",
    "PROJECT_SCHEME_NAME_FIELD": "scheme__name",

    "PROJECT_DISTRICT_ID_FIELD": "district_id",
    "PROJECT_DISTRICT_NAME_FIELD": "district__name",

    "AA_PROJECT_FIELD": "project_id",
    "AA_AMOUNT_FIELD": "amount",

    "AGREEMENT_PROJECT_FIELD": "project_id",
    "AGREEMENT_AMOUNT_FIELD": "amount",

    "REVISED_AA_PROJECT_FIELD": "project_id",
    "REVISED_AA_AMOUNT_FIELD": "amount",

    # Optional
    "PROJECT_FINANCIAL_YEAR_FIELD": "financial_year_id",
}
