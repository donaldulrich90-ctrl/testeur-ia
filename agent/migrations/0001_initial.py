import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("core", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CarteApp",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("resume", models.TextField(blank=True, verbose_name="Résumé fonctionnel")),
                ("maj_le", models.DateTimeField(auto_now=True)),
                ("projet", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                                related_name="carte", to="core.projetcible")),
            ],
        ),
        migrations.CreateModel(
            name="PageDecouverte",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("url", models.URLField(max_length=1000)),
                ("titre", models.CharField(blank=True, max_length=300)),
                ("type_page", models.CharField(blank=True, max_length=40)),
                ("resume", models.TextField(blank=True)),
                ("nb_elements", models.PositiveIntegerField(default=0)),
                ("capture", models.FileField(blank=True, upload_to="captures/%Y/%m/")),
                ("decouverte_le", models.DateTimeField(auto_now_add=True)),
                ("carte", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                            related_name="pages", to="agent.carteapp")),
            ],
            options={"ordering": ["decouverte_le"]},
        ),
        migrations.CreateModel(
            name="Parcours",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nom", models.CharField(max_length=200)),
                ("etapes", models.JSONField(default=list)),
                ("role_requis", models.CharField(blank=True, max_length=80)),
                ("carte", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                            related_name="parcours", to="agent.carteapp")),
            ],
            options={"verbose_name_plural": "parcours"},
        ),
        migrations.CreateModel(
            name="Session",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("type", models.CharField(
                    choices=[("exploration", "Exploration"), ("test", "Test"), ("regression", "Non-régression")],
                    default="exploration", max_length=20)),
                ("statut", models.CharField(
                    choices=[("en_attente", "En attente"), ("en_cours", "En cours"), ("en_pause", "En pause"),
                             ("arret_demande", "Arrêt demandé"), ("terminee", "Terminée"),
                             ("echouee", "Échouée")],
                    default="en_attente", max_length=20)),
                ("nb_actions", models.PositiveIntegerField(default=0)),
                ("resume", models.TextField(blank=True)),
                ("erreur", models.TextField(blank=True)),
                ("cree_le", models.DateTimeField(auto_now_add=True)),
                ("debut", models.DateTimeField(blank=True, null=True)),
                ("fin", models.DateTimeField(blank=True, null=True)),
                ("compte", models.ForeignKey(blank=True, null=True,
                                             on_delete=django.db.models.deletion.SET_NULL, to="core.comptetest")),
                ("lancee_par", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 to=settings.AUTH_USER_MODEL)),
                ("projet", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                             related_name="sessions", to="core.projetcible")),
            ],
            options={"ordering": ["-cree_le"]},
        ),
        migrations.CreateModel(
            name="EvenementSession",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("horodatage", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("type", models.CharField(
                    choices=[("session.status", "Statut"), ("agent.thought", "Raisonnement"),
                             ("agent.action", "Action"), ("map.update", "Carte"),
                             ("browser.error", "Erreur navigateur"), ("user.instruction", "Consigne du client"),
                             ("agent.email", "E-mail lu")],
                    max_length=30)),
                ("contenu", models.JSONField(default=dict)),
                ("session", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                              related_name="evenements", to="agent.session")),
            ],
            options={"ordering": ["id"]},
        ),
        migrations.AddConstraint(
            model_name="pagedecouverte",
            constraint=models.UniqueConstraint(fields=("carte", "url"), name="page_unique_par_carte"),
        ),
        migrations.AddConstraint(
            model_name="parcours",
            constraint=models.UniqueConstraint(fields=("carte", "nom"), name="parcours_unique_par_carte"),
        ),
        migrations.AddIndex(
            model_name="evenementsession",
            index=models.Index(fields=["session", "type"], name="evt_session_type_idx"),
        ),
    ]
