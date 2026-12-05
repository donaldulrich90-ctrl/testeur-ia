"""Lecture des e-mails reçus par les comptes de test (API de Mailpit)."""
import re

import requests
from django.conf import settings

LIEN = re.compile(r"https?://[^\s\"'<>)]+")


def dernier_email(adresse: str) -> dict | None:
    """Renvoie le dernier e-mail reçu par `adresse` : objet, texte, liens."""
    base = settings.MAILPIT_API_URL.rstrip("/")
    rep = requests.get(
        f"{base}/api/v1/search", params={"query": f"to:{adresse}", "limit": 1}, timeout=10
    )
    rep.raise_for_status()
    messages = rep.json().get("messages") or []
    if not messages:
        return None
    detail = requests.get(f"{base}/api/v1/message/{messages[0]['ID']}", timeout=10)
    detail.raise_for_status()
    corps = detail.json()
    texte = corps.get("Text") or ""
    html = corps.get("HTML") or ""
    liens = list(dict.fromkeys(LIEN.findall(html + "\n" + texte)))
    return {
        "objet": corps.get("Subject", ""),
        "texte": texte[:2000],
        "liens": liens[:20],
    }
