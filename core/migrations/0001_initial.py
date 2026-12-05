import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import core.models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ProjetCible",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nom", models.CharField(max_length=120)),
                ("url_base", models.URLField(verbose_name="URL de l'application")),
                ("environnement", models.CharField(
                    choices=[("staging", "Staging / pré-production"), ("production", "Production"),
                             ("dev", "Développement")],
                    default="staging", max_length=20)),
                ("domaines_autorises", models.TextField(
                    blank=True,
                    help_text="Un domaine par ligne (ex. api.mon-app.com). Le domaine de l'URL principale "
                              "est toujours autorisé.",
                    verbose_name="Autres domaines autorisés")),
                ("instructions", models.TextField(
                    blank=True,
                    help_text="Ex. : « Ne jamais valider de paiement », « Tester surtout les commandes ».",
                    verbose_name="Consignes pour l'agent")),
                ("jeton_verification", models.CharField(default=core.models.nouveau_jeton, editable=False,
                                                        max_length=64)),
                ("domaine_verifie", models.BooleanField(default=False)),
                ("verifie_le", models.DateTimeField(blank=True, null=True)),
                ("cree_le", models.DateTimeField(auto_now_add=True)),
                ("proprietaire", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                   related_name="projets", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "projet cible", "ordering": ["-cree_le"]},
        ),
        migrations.CreateModel(
            name="CompteTest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("libelle", models.CharField(default="utilisateur", max_length=80, verbose_name="Rôle visé")),
                ("prenom", models.CharField(max_length=60)),
                ("nom", models.CharField(max_length=60)),
                ("email", models.EmailField(max_length=254)),
                ("mot_de_passe_chiffre", models.TextField(editable=False)),
                ("statut", models.CharField(
                    choices=[("prevu", "Prévu"), ("cree", "Créé"), ("confirme", "Confirmé"), ("bloque", "Bloqué")],
                    default="prevu", max_length=20)),
                ("cree_le", models.DateTimeField(auto_now_add=True)),
                ("projet", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                             related_name="comptes", to="core.projetcible")),
            ],
            options={"verbose_name": "compte de test", "ordering": ["-cree_le"]},
        ),
    ]
