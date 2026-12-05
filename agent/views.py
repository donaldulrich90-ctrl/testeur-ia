from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.forms import ConsigneForm
from core.models import ProjetCible

from .events import emettre
from .models import EvenementSession, PageDecouverte, Session
from .tasks import lancer_session


@login_required
@require_POST
def session_lancer(request, projet_pk):
    projet = get_object_or_404(ProjetCible, pk=projet_pk, proprietaire=request.user)
    if not projet.domaine_verifie:
        messages.error(request, "Vérifie d'abord la propriété du domaine.")
        return redirect("projet_detail", pk=projet.pk)
    en_cours = projet.sessions.filter(statut__in=Session.ACTIVES).first()
    if en_cours:
        messages.info(request, "Une session est déjà en cours pour ce projet.")
        return redirect("session_live", pk=en_cours.pk)

    session = Session.objects.create(projet=projet, lancee_par=request.user)
    form = ConsigneForm(request.POST)
    if form.is_valid() and form.cleaned_data["consigne"]:
        emettre(session, EvenementSession.Type.CONSIGNE,
                {"texte": form.cleaned_data["consigne"], "auteur": request.user.get_username()})
    lancer_session.delay(session.pk)
    return redirect("session_live", pk=session.pk)


@login_required
def session_live(request, pk):
    session = get_object_or_404(
        Session.objects.select_related("projet", "compte"), pk=pk, projet__proprietaire=request.user
    )
    return render(request, "agent/session_live.html", {
        "session": session, "projet": session.projet, "fuseau": settings.TIME_ZONE,
    })


@login_required
def capture_page(request, pk):
    """Sert la capture d'une page découverte, uniquement à son propriétaire."""
    page = get_object_or_404(PageDecouverte, pk=pk, carte__projet__proprietaire=request.user)
    if not page.capture:
        raise Http404
    return FileResponse(page.capture.open("rb"), content_type="image/jpeg")
