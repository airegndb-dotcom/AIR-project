"""Settings come from environment variables. See server/README.md for the list."""

import os
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from . import assistant

BASE_DIR = Path(__file__).resolve().parent.parent


def flag(name):
    return os.environ.get(name, "") == "1"


# Development mode is opt-in, so a forgotten setting fails safe.
DEBUG = flag("APP_DEV")
SECRET_KEY = os.environ.get("APP_SECRET_KEY") or ("dev-only" if DEBUG else "")
if not SECRET_KEY:
    raise ImproperlyConfigured("Set APP_SECRET_KEY (or APP_DEV=1 for development).")
ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get("APP_HOSTS", "").split(",") if h.strip()
]
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in ALLOWED_HOSTS]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "axes",
    "offices",
]
MIDDLEWARE = [
    "config.health.HealthMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "offices.middleware.PlainTextMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "offices.middleware.SignInFirstMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "offices.middleware.OfficeAccessMiddleware",
    "axes.middleware.AxesMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

if os.environ.get("APP_DB_NAME"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["APP_DB_NAME"],
            "USER": os.environ.get("APP_DB_USER", ""),
            "PASSWORD": os.environ.get("APP_DB_PASSWORD", ""),
            "HOST": os.environ.get("APP_DB_HOST", "localhost"),
            "PORT": os.environ.get("APP_DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.environ.get("APP_DB_FILE") or BASE_DIR / "data.sqlite3",
            "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 20},
        }
    }
DATABASES["default"]["ATOMIC_REQUESTS"] = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "offices.User"
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]
_V = "django.contrib.auth.password_validation."
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": _V + "UserAttributeSimilarityValidator"},
    {"NAME": _V + "MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": _V + "CommonPasswordValidator"},
    {"NAME": _V + "NumericPasswordValidator"},
]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "login"

# Five wrong passwords lock that username from that computer for 15 minutes.
AXES_FAILURE_LIMIT = 5
AXES_VERBOSE = False  # its messages show the visitor's browser description
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
# Otherwise one wrong attempt every few minutes keeps somebody locked out for ever.
AXES_RESET_COOL_OFF_ON_FAILURE_DURING_LOCKOUT = False
AXES_LOCKOUT_TEMPLATE = "registration/locked.html"

# Signed out after one hour without activity, or when the browser closes.
SESSION_COOKIE_AGE = 3600
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True

if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    # Only when a proxy in front always sets this header itself.
    if flag("APP_BEHIND_PROXY"):
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

    # Warnings and errors go to the server log, without personal data.
    LOGGING = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "private": {
                "()": "config.logs.PrivateFormatter",
                "format": "%(levelname)s %(name)s: %(message)s",
            }
        },
        "handlers": {"log": {"class": "logging.StreamHandler", "formatter": "private"}},
        "root": {"handlers": ["log"], "level": "WARNING"},
        "loggers": {
            # Below this level are only pages that were not found or not allowed.
            "django.request": {"level": "ERROR"},
            # Requests with a wrong host name, mostly from scanners.
            "django.security.DisallowedHost": {"level": "CRITICAL"},
            # Its own notes can quote what was asked. offices/chat/provider.py says what failed.
            "anthropic": {"level": "CRITICAL"},
            "httpx2": {"level": "CRITICAL"},
        },
    }

LANGUAGE_CODE = "en"
TIME_ZONE = "Asia/Kolkata"
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Google Translate in the full sheet, which asks first. docs/HOSTING.md has the reasons.
SHEET_TRANSLATE = not flag("APP_NO_TRANSLATE")

# The office's own sheet, shown unchanged to signed-in office staff. Never commit it.
SHEET_FILE = Path(os.environ.get("APP_SHEETS") or BASE_DIR / "private") / "sheet.html"

# The office assistant. Without a key and a model name there is none. See server/README.md.
ASSISTANT = assistant.read(os.environ)
