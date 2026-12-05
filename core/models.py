import secrets
from urllib.parse import urlparse

from django.conf import settings
from django.db import models

from .crypto import chiffrer, dechiffrer


def nouveau_jeton():
    return secrets.token_urlsafe(24)


class ProjetCible(models.Model):
    """Une application web que le client veut faire tester."""

    class Environnement(models.TextChoices):
        STAGING = "staging", "Staging / pré-production"
        PRODUCTION = "production", "Production"
        LOCAL = "dev", "Développement"

    proprietaire = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="projets"
    )
    nom = models.CharField(max_length=120)
    url_base = models.URLField("URL de l'application")
    environnement = models.CharField(
        max_length=20, choices=Environnement.choices, default=Environnement.STAGING
    )
    domaines_autorises = models.TextField(
        "Autres domaines autorisés",
        blank=True,
        help_text="Un domaine par ligne (ex. api.mon-app.com). "
        "Le domaine de l'URL principale est toujours autorisé.",
    )
    instructions = models.TextField(
        "Consignes pour l'agent",
        blank=True,
        help_text="Ex. : « Ne jamais valider de paiement », « Tester surtout les commandes ».",
    )
    jeton_verification = models.CharField(max_length=64, default=nouveau_jeton, editable=False)
    domaine_verifie = models.BooleanField(default=False)
    verifie_le = models.DateTimeField(null=True, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "projet cible"

    def __str__(self):
        return self.nom

    @property
    def domaine(self) -> str:
        return (urlparse(self.url_base).hostname or "").lower()

    def liste_domaines(self) -> list[str]:
        autres = [d.strip().lower() for d in self.domaines_autorises.splitlines() if d.strip()]
        return [self.domaine, *autres]

    def est_autorise(self, url: str) -> bool:
        """Vrai si l'URL appartient au périmètre déclaré (domaine ou sous-domaine)."""
        hote = (urlparse(url).hostname or "").lower()
        if not hote:
            return False
        return any(hote == d or hote.endswith("." + d) for d in self.liste_domaines())


class CompteTest(models.Model):
    """Identité fictive créée par l'agent dans l'application testée."""

    class Statut(models.TextChoices):
        PREVU = "prevu", "Prévu"
        CREE = "cree", "Créé"
        CONFIRME = "confirme", "Confirmé"
        BLOQUE = "bloque", "Bloqué"

    projet = models.ForeignKey(ProjetCible, on_delete=models.CASCADE, related_name="comptes")
    libelle = models.CharField("Rôle visé", max_length=80, default="utilisateur")
    prenom = models.CharField(max_length=60)
    nom = models.CharField(max_length=60)
    email = models.EmailField()
    mot_de_passe_chiffre = models.TextField(editable=False)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.PREVU)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-cree_le"]
        verbose_name = "compte de test"

    def __str__(self):
        return f"{self.email} ({self.get_statut_display()})"

    @property
    def mot_de_passe(self) -> str:
        return dechiffrer(self.mot_de_passe_chiffre)

    @mot_de_passe.setter
    def mot_de_passe(self, valeur: str):
        self.mot_de_passe_chiffre = chiffrer(valeur)
