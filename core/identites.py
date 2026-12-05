"""Génération d'identités fictives pour les comptes de test."""
import secrets
import string

from django.conf import settings

from .models import CompteTest, ProjetCible

PRENOMS = ["Awa", "Issa", "Mariam", "Moussa", "Fatou", "Ali", "Salif", "Aminata", "Paul", "Claire"]
NOMS = ["Testeur", "Kabore", "Sawadogo", "Traore", "Ouattara", "Diallo", "Martin", "Bernard"]


def mot_de_passe_solide(longueur: int = 16) -> str:
    """Mot de passe accepté par la plupart des règles (maj, min, chiffre, symbole)."""
    alphabet = string.ascii_letters + string.digits
    base = [
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.digits),
        secrets.choice("!@#$%*-_"),
    ]
    base += [secrets.choice(alphabet) for _ in range(longueur - len(base))]
    secrets.SystemRandom().shuffle(base)
    return "".join(base)


def creer_compte_test(projet: ProjetCible, libelle: str = "utilisateur") -> CompteTest:
    prenom = secrets.choice(PRENOMS)
    nom = secrets.choice(NOMS)
    suffixe = secrets.token_hex(3)
    email = f"{prenom.lower()}.{nom.lower()}.{suffixe}@{settings.TEST_EMAIL_DOMAIN}"
    compte = CompteTest(projet=projet, libelle=libelle, prenom=prenom, nom=nom, email=email)
    compte.mot_de_passe = mot_de_passe_solide()
    compte.save()
    return compte
