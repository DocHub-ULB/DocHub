import logging
import subprocess
from pathlib import Path

import environ

# First checks if the secrets are not stored in tmpfs by Docker
# https://django-environ.readthedocs.io/en/latest/tips.html#docker-style-file-based-variables

logger = logging.getLogger(__name__)

env = environ.FileAwareEnv()

# Set the project base directory
BASE_DIR = Path(__file__).resolve().parent.parent

# Take environment variables from .env file
environ.Env.read_env(BASE_DIR / ".env")

DEBUG = env.bool("DEBUG", default=True)

# Require the secret key if we are not in debug mode
if DEBUG:
    SECRET_KEY = env("SECRET_KEY", default="zisisverysecraite")
else:
    SECRET_KEY = env("SECRET_KEY")

ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["127.0.0.1", "localhost", "*"])
USE_X_FORWARDED_HOST = env.bool("USE_X_FORWARDED_HOST", default=True)
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "django.contrib.humanize",
    "django.contrib.postgres",
    "www",
    "documents",
    "users",
    "catalog",
    "tags",
    "search",
    "moderation",
    "stats",
]


BASE_URL = env("BASE_URL", default="https://dochub.be/")

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
]

ROOT_URLCONF = "www.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.request",
                "django.template.context_processors.debug",
                "django.template.context_processors.i18n",
                "django.template.context_processors.media",
                "django.template.context_processors.static",
                "django.template.context_processors.tz",
                "django.contrib.messages.context_processors.messages",
                "www.context_processors.version",
                "www.context_processors.login_method",
            ],
        },
    },
]

DATABASES = {
    "default": env.db_url("DB_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite'}")
}

# Password validation
# https://docs.djangoproject.com/en/6.0/ref/settings/#auth-password-validators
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

MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

WSGI_APPLICATION = "www.wsgi.application"
AUTH_USER_MODEL = "users.User"
LOGIN_REDIRECT_URL = "index"
LOGIN_URL = "/login"

AUTHENTICATION_BACKENDS = [
    "users.authBackend.UlbCasBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# Log in with ULB's CAS (auth.ulb.be). When CAS is down, set CAS_ENABLED=False:
# the login button then sends a link and a code to the student's ULB address
# (users/email_login.py).
CAS_ENABLED = env.bool("CAS_ENABLED", default=True)

# Outgoing email. In production, set EMAIL_HOST, and if needed EMAIL_PORT,
# EMAIL_USERNAME, EMAIL_PASSWORD and EMAIL_USE_TLS / EMAIL_USE_SSL.
# Without EMAIL_HOST, Django prints the emails in the console.
if env("EMAIL_HOST", default=None):
    MAILERS = {
        "default": {
            "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
            "OPTIONS": {
                "host": env("EMAIL_HOST"),
                "port": env.int("EMAIL_PORT", default=587),
                "username": env("EMAIL_USERNAME", default=""),
                "password": env("EMAIL_PASSWORD", default=""),
                "use_tls": env.bool("EMAIL_USE_TLS", default=True),
                "use_ssl": env.bool("EMAIL_USE_SSL", default=False),
                # Bound SMTP waits on the shared Celery worker.
                "timeout": 10,
            },
        }
    }
else:
    MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="DocHub <contact@dochub.be>")

# Internationalization
# https://docs.djangoproject.com/en/6.0/topics/i18n/

LANGUAGE_CODE = "fr-be"
TIME_ZONE = "Europe/Brussels"
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.0/howto/static-files/

STATICFILES_DIRS = [
    BASE_DIR / "static",
]

STATIC_URL = "/static/"
MEDIA_URL = "/media/"

STATIC_ROOT = env("STATIC_ROOT", default=BASE_DIR / "collected_static")
MEDIA_ROOT = env("MEDIA_ROOT", default=BASE_DIR / "media")

BROKER_URL = env("REDIS_BROKER", default="redis://localhost:6379/0")

CACHES = {"default": env.cache_url("CACHE_URL", default="dummycache://")}

SENTRY_DSN = env("SENTRY_DSN", default=None)


def _git_describe() -> str | None:
    try:
        result = subprocess.run(
            ["git", "describe", "--tags", "--dirty", "--always"],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=2,
            check=True,
        )
    except (subprocess.SubprocessError, FileNotFoundError):
        return None
    return result.stdout.strip() or None


GIT_DESCRIBE = _git_describe()

FILE_STORAGE = "django.core.files.storage.FileSystemStorage"

# Only configure S3 storage if we have a STORAGE_ENDPOINT env variable else, default to the local filesystem
if env("STORAGE_ENDPOINT", default=None):
    FILE_STORAGE = "storages.backends.s3boto3.S3Boto3Storage"

    # https://django-storages.readthedocs.io/en/latest/backends/amazon-S3.html
    AWS_S3_ENDPOINT_URL = env("STORAGE_ENDPOINT")
    AWS_S3_ACCESS_KEY_ID = env("STORAGE_ACCESS_KEY")
    AWS_S3_SECRET_ACCESS_KEY = env("STORAGE_SECRET_KEY")
    AWS_STORAGE_BUCKET_NAME = env("STORAGE_MEDIA_BUCKET_NAME")
elif not DEBUG:
    logger.warning(
        "Warning: no storage configured but DEBUG=False, using local filesystem."
    )
    logger.warning("You DO NOT want this in production!")

STORAGES = {
    "default": {
        "BACKEND": FILE_STORAGE,
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

if DEBUG:
    INSTALLED_APPS.extend(["django_extensions"])

    INTERNAL_IPS = [
        "127.0.0.1",
        "localhost",
        "0.0.0.0",
    ]

    if env.bool("DDT", default=False):
        MIDDLEWARE.extend(["debug_toolbar.middleware.DebugToolbarMiddleware"])
        INSTALLED_APPS.extend(["debug_toolbar"])
else:
    if SENTRY_DSN is not None:
        import sentry_sdk

        sentry_sdk.init(
            dsn=SENTRY_DSN,
            traces_sample_rate=1.0,
            # Login secrets can appear in POST bodies and worker/view locals.
            data_collection={
                "user_info": False,
                "cookies": {"mode": "off"},
                "http_bodies": [],
                "stack_frame_variables": False,
            },
        )

    SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"

    WHITENOISE_ROOT = BASE_DIR / "static" / "root"


REJECTED_FILE_FORMATS = (".zip", ".tar", ".gz", ".rar")

# Add an escape hatch if we really need to customise something
# special at the end in production or elsewhere
# PS: you should try with environment variables first.
try:
    from .local_settings import *
except ImportError:
    pass

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "rich": {
            "format": "%(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "rich.logging.RichHandler",
            "formatter": "rich",
            "rich_tracebacks": True,
            "show_path": False,
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
}
