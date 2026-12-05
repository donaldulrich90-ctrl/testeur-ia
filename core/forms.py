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


MAX_COMPTES_PAR_ENVOI = 20


class CompteFourniForm(forms.Form):
    """Compte existant donné à l'agent, pour les applications sans inscription libre."""

    libelle = forms.CharField(
        label="Rôle de ce compte", max_length=80, initial="utilisateur",
        widget=forms.TextInput(attrs={"placeholder": "Ex. : société minière"}),
    )
    identifiants = forms.CharField(
        label="Identifiant(s) de connexion",
        widget=forms.Textarea(attrs={"rows": 3, "autocomplete": "off",
                                     "placeholder": "demo.mine : société minière\ndemo.securite : sécurité"}),
        help_text="Un compte par ligne, avec son rôle après « : » si tu veux. "
        "Tous les comptes de la liste reçoivent le même mot de passe.",
    )
    mot_de_passe = forms.CharField(
        label="Mot de passe", max_length=200,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Stocké chiffré ; jamais affiché, ni envoyé à l'IA.",
    )

    def clean_identifiants(self):
        """Renvoie une liste de couples (identifiant, rôle ou chaîne vide)."""
        comptes, vus = [], set()
        for ligne in self.cleaned_data["identifiants"].splitlines():
            identifiant, _, role = ligne.partition(":")
            identifiant, role = identifiant.strip(), role.strip()
            if not identifiant or identifiant in vus:
                continue
            if len(identifiant) > 150 or " " in identifiant:
                raise forms.ValidationError(f"Identifiant invalide : « {identifiant[:40]} ».")
            vus.add(identifiant)
            comptes.append((identifiant, role[:80]))
        if not comptes:
            raise forms.ValidationError("Indique au moins un identifiant.")
        if len(comptes) > MAX_COMPTES_PAR_ENVOI:
            raise forms.ValidationError(f"{MAX_COMPTES_PAR_ENVOI} comptes au plus par envoi.")
        return comptes


class LancementForm(forms.Form):
    """Lancement d'une session : consigne facultative et compte à utiliser."""

    consigne = forms.CharField(
        required=False, max_length=500,
        widget=forms.TextInput(attrs={"placeholder": "Ex. : explore surtout l'espace administrateur"}),
    )
    compte = forms.ModelChoiceField(queryset=None, required=False, empty_label="Le dernier compte fourni")

    def __init__(self, *args, projet, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["compte"].queryset = projet.comptes.filter(fourni=True).order_by("identifiant")
        self.fields["compte"].label_from_instance = (
            lambda c: f"{c.login} — {c.libelle}" if c.libelle else c.login
        )
