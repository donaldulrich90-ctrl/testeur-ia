from django.conf import settings
from django.db import models

from core.models import CompteTest, ProjetCible


class CarteApp(models.Model):
    """Ce que l'agent a appris d'une application : sa mémoire entre deux sessions."""

    projet = models.OneToOneField(ProjetCible, on_delete=models.CASCADE, related_name="carte")
    resume = models.TextField("Résumé fonctionnel", blank=True)
    maj_le = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Carte de {self.projet}"


class PageDecouverte(models.Model):
    carte = models.ForeignKey(CarteApp, on_delete=models.CASCADE, related_name="pages")
    url = models.URLField(max_length=1000)
    titre = models.CharField(max_length=300, blank=True)
    type_page = models.CharField(max_length=40, blank=True)
    resume = models.TextField(blank=True)
    nb_elements = models.PositiveIntegerField(default=0)
    capture = models.FileField(upload_to="captures/%Y/%m/", blank=True)
    decouverte_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["decouverte_le"]
        constraints = [models.UniqueConstraint(fields=["carte", "url"], name="page_unique_par_carte")]

    def __str__(self):
        return self.titre or self.url


class Parcours(models.Model):
    """Enchaînement d'étapes ayant un sens métier (ex. « passer une commande »)."""

    carte = models.ForeignKey(CarteApp, on_delete=models.CASCADE, related_name="parcours")
    nom = models.CharField(max_length=200)
    etapes = models.JSONField(default=list)
    role_requis = models.CharField(max_length=80, blank=True)

    class Meta:
        verbose_name_plural = "parcours"
        constraints = [models.UniqueConstraint(fields=["carte", "nom"], name="parcours_unique_par_carte")]

    def __str__(self):
        return self.nom


class Session(models.Model):
    class Type(models.TextChoices):
        EXPLORATION = "exploration", "Exploration"
        TEST = "test", "Test"  # phase 2
        REGRESSION = "regression", "Non-régression"  # phase 3

    class Statut(models.TextChoices):
        EN_ATTENTE = "en_attente", "En attente"
        EN_COURS = "en_cours", "En cours"
        EN_PAUSE = "en_pause", "En pause"
        ARRET_DEMANDE = "arret_demande", "Arrêt demandé"
        TERMINEE = "terminee", "Terminée"
        ECHOUEE = "echouee", "Échouée"

    ACTIVES = (Statut.EN_ATTENTE, Statut.EN_COURS, Statut.EN_PAUSE, Statut.ARRET_DEMANDE)

    projet = models.ForeignKey(ProjetCible, on_delete=models.CASCADE, related_name="sessions")
    compte = models.ForeignKey(CompteTest, null=True, blank=True, on_delete=models.SET_NULL)
    lancee_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    type = models.CharField(max_length=20, choices=Type.choices, default=Type.EXPLORATION)
    statut = models.CharField(max_length=20, choices=Statut.choices, default=Statut.EN_ATTENTE)
    nb_actions = models.PositiveIntegerField(default=0)
    resume = models.TextField(blank=True)
    erreur = models.TextField(blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    debut = models.DateTimeField(null=True, blank=True)
    fin = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-cree_le"]

    def __str__(self):
        return f"Session #{self.pk} – {self.projet}"

    @property
    def active(self) -> bool:
        return self.statut in self.ACTIVES

    @property
    def minutes(self) -> float:
        if not self.debut:
            return 0
        from django.utils import timezone

        return round(((self.fin or timezone.now()) - self.debut).total_seconds() / 60, 1)


class EvenementSession(models.Model):
    """Journal de la session : sert au flux en direct et à la relecture."""

    class Type(models.TextChoices):
        STATUT = "session.status", "Statut"
        PENSEE = "agent.thought", "Raisonnement"
        ACTION = "agent.action", "Action"
        CARTE = "map.update", "Carte"
        ERREUR = "browser.error", "Erreur navigateur"
        CONSIGNE = "user.instruction", "Consigne du client"
        EMAIL = "agent.email", "E-mail lu"

    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="evenements")
    horodatage = models.DateTimeField(auto_now_add=True, db_index=True)
    type = models.CharField(max_length=30, choices=Type.choices)
    contenu = models.JSONField(default=dict)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["session", "type"], name="evt_session_type_idx")]

    def en_message(self) -> dict:
        return {
            "id": self.id,
            "type": self.type,
            "horodatage": self.horodatage.isoformat(),
            "contenu": self.contenu,
        }
