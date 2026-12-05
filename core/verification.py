"""Preuve de propriété du domaine avant toute session de test.

Deux méthodes, comme Google Search Console :
  1. un fichier https://<domaine>/.well-known/testeur-verification.txt contenant le jeton ;
  2. un enregistrement DNS TXT « testeur-verification=<jeton> » sur le domaine.
"""
import logging
from urllib.parse import urlparse

import dns.resolver
import requests
from django.conf import settings
from django.utils import timezone

from .models import ProjetCible

log = logging.getLogger(__name__)


def _par_fichier(projet: ProjetCible) -> bool:
    url = urlparse(projet.url_base)
    if url.scheme not in ("http", "https"):
        return False
    cible = f"{url.scheme}://{url.netloc}{settings.VERIFICATION_FICHIER}"
    try:
        rep = requests.get(cible, timeout=8, allow_redirects=False)
    except requests.RequestException as exc:
        log.info("Vérification fichier impossible pour %s : %s", cible, exc)
        return False
    return rep.status_code == 200 and projet.jeton_verification in rep.text[:500]


def _par_dns(projet: ProjetCible) -> bool:
    attendu = settings.VERIFICATION_PREFIXE_DNS + projet.jeton_verification
    try:
        reponses = dns.resolver.resolve(projet.domaine, "TXT", lifetime=8)
    except Exception as exc:  # NXDOMAIN, délai dépassé, etc.
        log.info("Vérification DNS impossible pour %s : %s", projet.domaine, exc)
        return False
    for r in reponses:
        texte = b"".join(r.strings).decode(errors="ignore")
        if texte.strip() == attendu:
            return True
    return False


def verifier_domaine(projet: ProjetCible) -> bool:
    ok = _par_fichier(projet) or _par_dns(projet)
    if ok and not projet.domaine_verifie:
        projet.domaine_verifie = True
        projet.verifie_le = timezone.now()
        projet.save(update_fields=["domaine_verifie", "verifie_le"])
    return ok
