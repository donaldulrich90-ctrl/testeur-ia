"""Chiffrement des secrets des comptes de test (Fernet, clé dans FERNET_KEY)."""
from cryptography.fernet import Fernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _fernet():
    if not settings.FERNET_KEY:
        raise ImproperlyConfigured("FERNET_KEY manquante : voir .env.example")
    return Fernet(settings.FERNET_KEY.encode())


def chiffrer(texte: str) -> str:
    return _fernet().encrypt(texte.encode()).decode()


def dechiffrer(jeton: str) -> str:
    return _fernet().decrypt(jeton.encode()).decode()
