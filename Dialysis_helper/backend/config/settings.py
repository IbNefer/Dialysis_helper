from datetime import timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(DJANGO_DEBUG=(bool, False))
env_file = BASE_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(env_file)

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "corsheaders",
    "apps.core",
    "apps.accounts",
    "apps.clinical",
    "apps.audit",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.audit.middleware.AuditMiddleware",
]

ROOT_URLCONF = "config.urls"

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

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {"default": env.db("DATABASE_URL")}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es"
TIME_ZONE = "America/Santo_Domingo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.ScopedRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        "invitations": env("THROTTLE_INVITATIONS", default="20/min"),
        "login": env("THROTTLE_LOGIN", default="10/min"),
        "mfa": env("THROTTLE_MFA", default="10/min"),
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "DP-Hogar API",
    "DESCRIPTION": "API de la plataforma de seguimiento de dialisis peritoneal domiciliaria.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "ConcentracionEnum": "apps.clinical.models.Concentracion",
        "EstadoAlertaEnum": "apps.clinical.models.Alert.Estado",
        "EstadoPacienteEnum": "apps.clinical.services.PATIENT_STATUS_CHOICES",
    },
}

# --- Reglas del dominio ---------------------------------------------------------------------

# Versión vigente del texto de consentimiento (debe coincidir con la app móvil).
CONSENT_VERSION = env("CONSENT_VERSION", default="1.0")

# Horas que dura un código de invitación (formato DPH-XXXX-XXXX).
INVITATION_TTL_HOURS = env.int("INVITATION_TTL_HOURS", default=72)

# Horas en las que quien hizo un registro clínico todavía puede corregirlo o borrarlo.
CLINICAL_EDIT_WINDOW_HOURS = env.int("CLINICAL_EDIT_WINDOW_HOURS", default=24)

# Límite diario de líquidos cuando el paciente aún no tiene prescripción.
DEFAULT_FLUID_LIMIT_ML = env.int("DEFAULT_FLUID_LIMIT_ML", default=1000)

# Rangos de EJEMPLO para generar alertas. NO son criterios clínicos: el equipo de salud
# define los de cada paciente en /api/clinical/patients/<id>/thresholds/.
CLINICAL_DEFAULT_RANGES = {
    "peso_min_kg": 40,
    "peso_max_kg": 120,
    "sistolica_min": 90,
    "sistolica_max": 140,
    "diastolica_min": 60,
    "diastolica_max": 90,
    "temperatura_max_c": 37.5,
    "glucosa_min": 70,
    "glucosa_max": 250,
    "balance_min_ml": -200,
    "ganancia_peso_48h_kg": 1.5,
}

# Alertas fuera de rango repetidas: a partir de este número en el mismo día y por la misma regla
# solo se cuenta la repetición en la última alerta. Las urgentes nunca se agrupan.
ALERT_REPEAT_LIMIT_PER_DAY = env.int("ALERT_REPEAT_LIMIT_PER_DAY", default=3)

# Horas sin ningún registro para considerar que un paciente está "sin registros".
NO_RECORDS_HOURS = env.int("NO_RECORDS_HOURS", default=48)

# Correo: en desarrollo se imprime en la consola del backend.
EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="DP-Hogar <no-responder@dphogar.local>")

CORS_ALLOWED_ORIGINS = env.list(
    "CORS_ALLOWED_ORIGINS",
    default=["http://localhost:5173", "http://localhost:3000"],
)

# --- Sesión web y segundo factor -------------------------------------------------------------

# Doctores y administradores entran con contraseña + código TOTP (app de autenticación).
MFA_ISSUER = env("MFA_ISSUER", default="DP-Hogar")
MFA_CHALLENGE_TTL_MINUTES = env.int("MFA_CHALLENGE_TTL_MINUTES", default=5)
MFA_MAX_ATTEMPTS = env.int("MFA_MAX_ATTEMPTS", default=5)
# Código fijo SOLO para las cuentas de prueba en desarrollo. Se ignora si DEBUG es False.
MFA_DEMO_CODE = env("MFA_DEMO_CODE", default="")

# La web recibe el refresh en una cookie HttpOnly; el access vive solo en memoria.
REFRESH_COOKIE_NAME = "dph_refresh"
REFRESH_COOKIE_PATH = "/api/accounts/"
REFRESH_COOKIE_SECURE = env.bool("REFRESH_COOKIE_SECURE", default=not DEBUG)
CSRF_COOKIE_SECURE = env.bool("CSRF_COOKIE_SECURE", default=not DEBUG)
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = env.bool("SESSION_COOKIE_SECURE", default=not DEBUG)
# Origen de la web (la petición llega por el rewrite de Next con el Origin del navegador).
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=["http://localhost:3000"])
