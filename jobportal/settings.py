import os
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default="", *, legacy=None):
    return os.environ.get(name, os.environ.get(legacy, default) if legacy else default).strip()


def csv_env(name, default="", *, legacy=None):
    return [item.strip() for item in env(name, default, legacy=legacy).split(",") if item.strip()]


IS_RENDER = os.environ.get("RENDER") == "true" or bool(env("RENDER_EXTERNAL_HOSTNAME"))
debug_value = env("DEBUG").lower()
# Some local tools set DEBUG to a build mode such as "release".
if debug_value not in {"0", "false", "1", "true"}:
    debug_value = env("DJANGO_DEBUG", "1").lower()
DEBUG = not IS_RENDER and debug_value in {"1", "true"}
SECRET_KEY = env("SECRET_KEY", legacy="DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Set SECRET_KEY for production.")
    local_key = BASE_DIR / ".django-secret"
    try:
        with local_key.open("x", encoding="utf-8") as key_file:
            key_file.write(get_random_secret_key())
    except FileExistsError:
        pass
    SECRET_KEY = local_key.read_text(encoding="utf-8").strip()

local_hosts = "localhost,127.0.0.1,[::1]" if DEBUG else ""
ALLOWED_HOSTS = csv_env("ALLOWED_HOSTS", local_hosts, legacy="DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = csv_env("CSRF_TRUSTED_ORIGINS", legacy="DJANGO_CSRF_TRUSTED_ORIGINS")
render_hostname = env("RENDER_EXTERNAL_HOSTNAME")
if render_hostname:
    if render_hostname not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(render_hostname)
    render_origin = f"https://{render_hostname}"
    if render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(render_origin)
if not DEBUG and not ALLOWED_HOSTS:
    raise ImproperlyConfigured("Set ALLOWED_HOSTS or provide a Render hostname.")

if IS_RENDER:
    # Render terminates TLS and forwards the original protocol to Gunicorn.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = not DEBUG
SECURE_HSTS_SECONDS = 0 if DEBUG else 31536000
SECURE_CONTENT_TYPE_NOSNIFF = True

AUTH_USER_MODEL = "accounts.CustomUser"

# Application definition

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "jobs",
    "rest_framework",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
if not DEBUG:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")

ROOT_URLCONF = "jobportal.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "jobportal.wsgi.application"


# Database
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases

database_url = env("DATABASE_URL")
if database_url:
    import dj_database_url

    if urlsplit(database_url).scheme not in {"postgres", "postgresql", "pgsql"}:
        raise ImproperlyConfigured("DATABASE_URL must be a PostgreSQL URL.")
    database = dj_database_url.parse(
        database_url, conn_max_age=60, conn_health_checks=True
    )
    if not DEBUG:
        options = database.setdefault("OPTIONS", {})
        if options.get("sslmode") not in {"require", "verify-ca", "verify-full"}:
            options["sslmode"] = "require"
    DATABASES = {"default": database}
elif not DEBUG:
    raise ImproperlyConfigured("Set DATABASE_URL to the PostgreSQL connection URL in production.")
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
            # Serialize the short write transaction that rechecks the job before applying.
            "OPTIONS": {"transaction_mode": "IMMEDIATE"},
        }
    }


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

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


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
PRIVATE_UPLOAD_ROOT = BASE_DIR / "private_uploads"

STORAGES: dict[str, dict[str, str | dict[str, str | bool | None]]] = {
    "default": {"BACKEND": "accounts.uploads.PrivateStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
if not DEBUG:
    STORAGES["staticfiles"]["BACKEND"] = "whitenoise.storage.CompressedManifestStaticFilesStorage"

bucket = env("PRIVATE_STORAGE_BUCKET")
if bucket:
    s3_options = {
        "bucket_name": bucket,
        "region_name": env("PRIVATE_STORAGE_REGION"),
        "access_key": env("PRIVATE_STORAGE_ACCESS_KEY_ID"),
        "secret_key": env("PRIVATE_STORAGE_SECRET_ACCESS_KEY"),
        "default_acl": None,
        "file_overwrite": False,
        "location": "private_uploads",
    }
    endpoint = env("PRIVATE_STORAGE_ENDPOINT_URL")
    if endpoint:
        if urlsplit(endpoint).scheme != "https" or not urlsplit(endpoint).hostname:
            raise ImproperlyConfigured("PRIVATE_STORAGE_ENDPOINT_URL must be an HTTPS URL.")
        s3_options.update(endpoint_url=endpoint, addressing_style="path")
    if not all(s3_options[key] for key in ("region_name", "access_key", "secret_key")):
        raise ImproperlyConfigured("Set PRIVATE_STORAGE_REGION, PRIVATE_STORAGE_ACCESS_KEY_ID, and PRIVATE_STORAGE_SECRET_ACCESS_KEY.")
    session_token = env("PRIVATE_STORAGE_SESSION_TOKEN")
    if session_token:
        s3_options["security_token"] = session_token
    STORAGES["private_uploads"] = {"BACKEND": "storages.backends.s3.S3Storage", "OPTIONS": s3_options}
elif not DEBUG:
    raise ImproperlyConfigured("Set PRIVATE_STORAGE_BUCKET for persistent private uploads in production.")
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "job_list"
LOGOUT_REDIRECT_URL = "job_list"


# Email
# https://docs.djangoproject.com/en/6.1/topics/email/#topic-email-configuration

if DEBUG:
    MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}
else:
    MAILERS = {
        "default": {
            "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
            "OPTIONS": {
                "host": env("SMTP_HOST", "localhost"),
                "port": int(env("SMTP_PORT", "587") or "587"),
                "username": env("SMTP_USER"),
                "password": env("SMTP_PASSWORD"),
                "use_tls": True,
                "timeout": 10,
            },
        },
    }
    DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "webmaster@localhost")
