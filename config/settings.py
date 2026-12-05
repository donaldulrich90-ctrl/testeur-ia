"""Réglages Django de la plateforme de test logiciel autonome.

Toutes les valeurs sensibles viennent des variables d'environnement
(voir .env.example), pour un déploiement direct sur Coolify.
"""
import os
import sys
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent


def env_texte(nom, defaut=""):
    """Valeur d'une variable ; une variable présente mais vide compte comme absente
    (Coolify transmet les variables non renseignées comme chaînes vides)."""
    return os.environ.get(nom) or defaut


def env_bool(nom, defaut=False):
    return env_texte(nom, str(defaut)).lower() in ("1", "true", "yes", "oui")


def env_entier(nom, defaut):
    try:
        return int(env_texte(nom, str(defaut)))
    except ValueError:
        return defaut


def env_liste(nom, defaut=""):
    return [v.strip() for v in os.environ.get(nom, defaut).split(",") if v.strip()]


SECRET_KEY = env_texte("SECRET_KEY", "change-moi-en-production")
DEBUG = env_bool("DEBUG", False)
# localhost reste toujours autorisé pour le contrôle de santé interne du conteneur
ALLOWED_HOSTS = env_liste("ALLOWED_HOSTS") + ["localhost", "127.0.0.1"]
CSRF_TRUSTED_ORIGINS = env_liste("CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "channels",
    "core",
    "agent",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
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
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}", conn_max_age=600
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Ouagadougou"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
EN_TEST = len(sys.argv) > 1 and sys.argv[1] == "test"
if EN_TEST:  # pas de manifeste collectstatic pendant les tests
    STORAGES["staticfiles"]["BACKEND"] = "django.contrib.staticfiles.storage.StaticFilesStorage"
MEDIA_URL = "media/"
MEDIA_ROOT = Path(env_texte("MEDIA_ROOT", str(BASE_DIR / "media")))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "tableau_de_bord"
LOGOUT_REDIRECT_URL = "login"

# --- Temps réel (Channels) et tâches de fond (Celery) -----------------------
REDIS_URL = env_texte("REDIS_URL", "redis://localhost:6379/0")

if REDIS_URL == "memory":  # tests automatiques, sans Redis
    CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
else:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {"hosts": [REDIS_URL], "capacity": 1500, "expiry": 30},
        }
    }

CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 60 * 60  # une session ne dépasse jamais une heure

# --- Sécurité des secrets ----------------------------------------------------
# Clé Fernet pour chiffrer les mots de passe des comptes de test : soit donnée telle
# quelle (FERNET_KEY), soit dérivée d'un secret aléatoire (FERNET_SECRET, généré par
# Coolify). Si l'une ou l'autre change, les mots de passe déjà chiffrés deviennent illisibles.
FERNET_KEY = env_texte("FERNET_KEY")
if not FERNET_KEY and os.environ.get("FERNET_SECRET"):
    import base64
    import hashlib

    FERNET_KEY = base64.urlsafe_b64encode(
        hashlib.sha256(os.environ["FERNET_SECRET"].encode()).digest()
    ).decode()

# --- Agent testeur -----------------------------------------------------------
ANTHROPIC_API_KEY = env_texte("ANTHROPIC_API_KEY")
AGENT_MODELE_IA = env_texte("AGENT_MODELE_IA", "claude-sonnet-5-5")
AGENT_MAX_ACTIONS = env_entier("AGENT_MAX_ACTIONS", 60)
AGENT_MAX_MINUTES = env_entier("AGENT_MAX_MINUTES", 20)
AGENT_HEADLESS = env_bool("AGENT_HEADLESS", True)

# Boîtes e-mail des comptes de test (Mailpit)
TEST_EMAIL_DOMAIN = env_texte("TEST_EMAIL_DOMAIN", "test.example.com")
MAILPIT_API_URL = env_texte("MAILPIT_API_URL", "http://mailpit:8025")

# Nom du fichier de preuve de propriété du domaine
VERIFICATION_FICHIER = "/.well-known/testeur-verification.txt"
VERIFICATION_PREFIXE_DNS = "testeur-verification="

# HTTPS=False tant que la plateforme est servie en http (adresse automatique sslip.io) :
# sinon le navigateur refuse les cookies de connexion.
HTTPS = env_bool("HTTPS", True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
if not DEBUG and HTTPS:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
