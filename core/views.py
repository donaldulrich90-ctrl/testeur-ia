from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import CompteFourniForm, LancementForm, ProjetForm
from .models import CompteTest, ProjetCible
from .verification import verifier_domaine


@login_required
def tableau_de_bord(request):
    projets = request.user.projets.all()
    return render(request, "core/tableau_de_bord.html", {"projets": projets})


@login_required
def projet_creer(request):
    form = ProjetForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        projet = form.save(commit=False)
        projet.proprietaire = request.user
        projet.save()
        messages.success(request, "Projet créé. Vérifie maintenant ton domaine.")
        return redirect("projet_detail", pk=projet.pk)
    return render(request, "core/projet_form.html", {"form": form})


@login_required
def projet_detail(request, pk):
    projet = get_object_or_404(ProjetCible, pk=pk, proprietaire=request.user)
    carte = getattr(projet, "carte", None)
    contexte = {
        "projet": projet,
        "comptes": projet.comptes.all()[:20],
        "compte_fourni": projet.comptes.filter(fourni=True).order_by("-pk").first(),
        "sessions": projet.sessions.select_related("compte")[:20],
        "carte": carte,
        "pages": carte.pages.all()[:100] if carte else [],
        "parcours": carte.parcours.all() if carte else [],
        "form_lancement": LancementForm(projet=projet),
        "nb_comptes_fournis": projet.comptes.filter(fourni=True).count(),
        "form_compte": CompteFourniForm(),
        "fichier_verification": settings.VERIFICATION_FICHIER,
        "prefixe_dns": settings.VERIFICATION_PREFIXE_DNS,
    }
    return render(request, "core/projet_detail.html", contexte)


@login_required
@require_POST
def projet_verifier(request, pk):
    projet = get_object_or_404(ProjetCible, pk=pk, proprietaire=request.user)
    if verifier_domaine(projet):
        messages.success(request, f"Domaine {projet.domaine} vérifié. Tu peux lancer une session.")
    else:
        messages.error(
            request,
            "Jeton introuvable. Vérifie le fichier ou l'enregistrement DNS "
            "(la propagation DNS peut prendre quelques minutes).",
        )
    return redirect("projet_detail", pk=projet.pk)


def sante(request):
    """Contrôle de santé pour Coolify : répond 200 si la base de données répond."""
    with connection.cursor() as curseur:
        curseur.execute("SELECT 1")
    return HttpResponse("ok", content_type="text/plain")


def connexion(request):
    """Page de connexion ; tant qu'aucun compte n'existe, envoie vers la création du gestionnaire."""
    if not get_user_model().objects.exists():
        return redirect("premier_compte")
    return auth_views.LoginView.as_view()(request)


def premier_compte(request):
    """Création du compte gestionnaire, possible une seule fois : quand la plateforme n'a aucun compte."""
    User = get_user_model()
    if User.objects.exists():
        return redirect("login")
    form = UserCreationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        gestionnaire = form.save(commit=False)
        gestionnaire.is_staff = True
        gestionnaire.is_superuser = True
        gestionnaire.save()
        login(request, gestionnaire)
        messages.success(request, "Compte gestionnaire créé. Bienvenue !")
        return redirect("tableau_de_bord")
    return render(request, "registration/premier_compte.html", {"form": form})


@login_required
@require_POST
def compte_fourni_ajouter(request, pk):
    projet = get_object_or_404(ProjetCible, pk=pk, proprietaire=request.user)
    form = CompteFourniForm(request.POST)
    if form.is_valid():
        noms = []
        for identifiant, role in form.cleaned_data["identifiants"]:
            # Un compte déjà connu est mis à jour (nouveau mot de passe, rôle) plutôt que dupliqué.
            compte = projet.comptes.filter(fourni=True, identifiant=identifiant).first() or CompteTest(
                projet=projet, fourni=True, identifiant=identifiant)
            compte.libelle = role or form.cleaned_data["libelle"]
            compte.mot_de_passe = form.cleaned_data["mot_de_passe"]
            compte.save()
            noms.append(identifiant)
        messages.success(request, f"{len(noms)} compte(s) enregistré(s) : {', '.join(noms)}.")
    else:
        erreurs = " ".join(e for liste in form.errors.values() for e in liste)
        messages.error(request, f"Compte non enregistré. {erreurs}")
    return redirect("projet_detail", pk=projet.pk)
