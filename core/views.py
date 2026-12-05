from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import ConsigneForm, ProjetForm
from .models import ProjetCible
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
        "sessions": projet.sessions.all()[:20],
        "carte": carte,
        "pages": carte.pages.all()[:100] if carte else [],
        "parcours": carte.parcours.all() if carte else [],
        "form_consigne": ConsigneForm(),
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
