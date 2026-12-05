from django import forms

from .models import ProjetCible


class ProjetForm(forms.ModelForm):
    certification = forms.BooleanField(
        label="Je certifie être propriétaire de cette application "
        "ou autorisé par son propriétaire à la faire tester.",
        required=True,
    )

    class Meta:
        model = ProjetCible
        fields = ["nom", "url_base", "environnement", "domaines_autorises", "instructions"]
        widgets = {
            "domaines_autorises": forms.Textarea(attrs={"rows": 3}),
            "instructions": forms.Textarea(attrs={"rows": 4}),
        }

    def clean_url_base(self):
        url = self.cleaned_data["url_base"]
        if not url.startswith(("http://", "https://")):
            raise forms.ValidationError("L'URL doit commencer par http:// ou https://")
        return url.rstrip("/")


class ConsigneForm(forms.Form):
    """Consigne facultative donnée au lancement d'une session."""

    consigne = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.TextInput(attrs={"placeholder": "Ex. : explore surtout l'espace administrateur"}),
    )


class CompteFourniForm(forms.Form):
    """Compte existant donné à l'agent, pour les applications sans inscription libre."""

    libelle = forms.CharField(
        label="Rôle de ce compte", max_length=80, initial="utilisateur",
        widget=forms.TextInput(attrs={"placeholder": "Ex. : société minière"}),
    )
    identifiant = forms.CharField(
        label="Identifiant de connexion", max_length=150,
        widget=forms.TextInput(attrs={"placeholder": "Ex. : demo.mine", "autocomplete": "off"}),
    )
    mot_de_passe = forms.CharField(
        label="Mot de passe", max_length=200,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Stocké chiffré ; jamais affiché, ni envoyé à l'IA.",
    )
