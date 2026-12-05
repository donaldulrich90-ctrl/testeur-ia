from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="comptetest",
            name="fourni",
            field=models.BooleanField(default=False, verbose_name="Compte fourni par le client"),
        ),
        migrations.AddField(
            model_name="comptetest",
            name="identifiant",
            field=models.CharField(
                blank=True,
                help_text="Nom d'utilisateur du compte fourni ; vide = l'e-mail sert d'identifiant.",
                max_length=150,
                verbose_name="Identifiant de connexion",
            ),
        ),
        migrations.AlterField(
            model_name="comptetest",
            name="email",
            field=models.EmailField(blank=True, max_length=254),
        ),
        migrations.AlterField(
            model_name="comptetest",
            name="nom",
            field=models.CharField(blank=True, max_length=60),
        ),
        migrations.AlterField(
            model_name="comptetest",
            name="prenom",
            field=models.CharField(blank=True, max_length=60),
        ),
    ]
