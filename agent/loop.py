"""Boucle d'exploration : observer → décider → agir → vérifier, jusqu'à la fin de la session."""
import logging
import time
from collections import deque
from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.utils import timezone
from playwright.sync_api import Error as PlaywrightError

from core.identites import creer_compte_test
from core.mailpit import dernier_email
from core.models import CompteTest

from . import llm
from .browser import HorsPerimetre, Navigateur
from .events import emettre, emettre_image, vider
from .models import CarteApp, EvenementSession, PageDecouverte, Parcours, Session

log = logging.getLogger(__name__)
E = EvenementSession.Type
S = Session.Statut

MARQUEURS = ("{{PRENOM}}", "{{NOM}}", "{{NOM_COMPLET}}", "{{EMAIL}}", "{{IDENTIFIANT}}", "{{MOT_DE_PASSE}}")


def _url_canonique(url: str) -> str:
    """Une page = schéma + hôte + chemin (sans paramètres ni ancre)."""
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, p.path.rstrip("/") or "/", "", ""))


def _remplacer_marqueurs(texte: str, compte: CompteTest) -> str:
    valeurs = {
        "{{PRENOM}}": compte.prenom,
        "{{NOM}}": compte.nom,
        "{{NOM_COMPLET}}": f"{compte.prenom} {compte.nom}",
        "{{EMAIL}}": compte.email,
        "{{IDENTIFIANT}}": compte.login,
        "{{MOT_DE_PASSE}}": compte.mot_de_passe,
    }
    for marqueur in MARQUEURS:
        if marqueur in texte:
            texte = texte.replace(marqueur, valeurs[marqueur])
    return texte


def _statut(session: Session, statut: str, libelle: str):
    emettre(session, E.STATUT, {"statut": statut, "libelle": libelle})


def _attendre_controle(session: Session, limite) -> str:
    """Applique pause / arrêt demandés depuis l'écran de suivi. Renvoie 'continuer' ou 'arreter'."""
    while True:
        session.refresh_from_db(fields=["statut"])
        if session.statut == S.ARRET_DEMANDE:
            return "arreter"
        if session.statut != S.EN_PAUSE or timezone.now() > limite:
            return "continuer"
        time.sleep(1)


def _enregistrer_page(carte: CarteApp, session: Session, obs) -> PageDecouverte:
    page, creee = PageDecouverte.objects.get_or_create(
        carte=carte,
        url=_url_canonique(obs.url)[:1000],
        defaults={"titre": obs.titre[:300], "nb_elements": len(obs.elements)},
    )
    if creee:
        page.capture.save(f"page-{page.pk}.jpg", ContentFile(obs.capture), save=True)
        emettre(session, E.CARTE, {"url": page.url, "titre": page.titre, "type": "", "nouvelle": True})
    return page


def _executer(nav: Navigateur, action: dict, compte: CompteTest, session: Session):
    """Exécute l'action. Renvoie (résultat lisible, e-mail lu ou None). Ne lève jamais pour une
    erreur « normale » de test (élément introuvable, délai) : l'agent doit pouvoir continuer."""
    type_ = action.get("type")
    eid = action.get("element_id")
    try:
        if type_ == "cliquer":
            nav.cliquer(eid)
            return "ok", None
        if type_ == "saisir":
            nav.saisir(eid, _remplacer_marqueurs(action.get("texte", ""), compte))
            return "ok", None
        if type_ == "touche":
            nav.touche(action.get("touche") or "Enter")
            return "ok", None
        if type_ == "aller_a":
            nav.aller(action.get("url", ""))
            return "ok", None
        if type_ == "defiler":
            nav.defiler()
            return "ok", None
        if type_ == "attendre":
            time.sleep(3)
            return "ok", None
        if type_ == "lire_email":
            if not compte.email:
                return "ce compte fourni n'a pas de boîte e-mail de test", None
            email = dernier_email(compte.email)
            if not email:
                return "aucun e-mail reçu pour l'instant", None
            emettre(session, E.EMAIL, {"objet": email["objet"], "liens": email["liens"][:5]})
            return f"e-mail reçu : « {email['objet']} »", email
        return f"action inconnue : {type_}", None
    except HorsPerimetre as exc:
        return f"refusé : {exc} est hors du périmètre autorisé", None
    except PlaywrightError as exc:
        return f"échec : {str(exc).splitlines()[0][:200]}", None
    except requests.RequestException as exc:
        return f"boîte e-mail indisponible : {exc}", None


def _enregistrer_decision(decision: dict, page: PageDecouverte, carte: CarteApp,
                          compte: CompteTest, session: Session):
    infos = decision.get("page") or {}
    if infos and not page.type_page:
        page.type_page = infos.get("type", "")[:40]
        page.resume = infos.get("resume", "")
        page.save(update_fields=["type_page", "resume"])
        emettre(session, E.CARTE, {"url": page.url, "titre": page.titre, "type": page.type_page,
                                   "resume": page.resume, "nouvelle": False})

    statut = decision.get("compte_statut")
    if statut in CompteTest.Statut.values and statut != compte.statut:
        compte.statut = statut
        compte.save(update_fields=["statut"])

    for p in decision.get("parcours") or []:
        if p.get("nom"):
            Parcours.objects.update_or_create(
                carte=carte,
                nom=p["nom"][:200],
                defaults={"etapes": p.get("etapes", [])[:30], "role_requis": p.get("role_requis", "")[:80]},
            )


def executer_session(session_id: int):
    session = Session.objects.select_related("projet", "compte").get(pk=session_id)
    projet = session.projet

    if session.statut == S.ARRET_DEMANDE:
        session.statut, session.fin = S.TERMINEE, timezone.now()
        session.resume = "Arrêtée avant le démarrage."
        session.save()
        _statut(session, session.statut, session.resume)
        return
    if not projet.domaine_verifie:
        session.statut, session.erreur = S.ECHOUEE, "Domaine non vérifié : session refusée."
        session.fin = timezone.now()
        session.save()
        _statut(session, session.statut, session.erreur)
        return

    session.statut = S.EN_COURS
    session.debut = timezone.now()
    session.save(update_fields=["statut", "debut"])
    limite = session.debut + timedelta(minutes=settings.AGENT_MAX_MINUTES)
    max_etapes = settings.AGENT_MAX_ACTIONS
    historique = deque(maxlen=12)
    email_lu = None
    raison = f"Nombre maximal d'actions atteint ({max_etapes})"

    try:
        carte, _ = CarteApp.objects.get_or_create(projet=projet)
        # Compte fourni par le client (applications sans inscription libre) en priorité,
        # sinon une identité fictive que l'agent inscrit lui-même.
        compte = (
            session.compte
            or projet.comptes.filter(fourni=True).order_by("-cree_le").first()
            or creer_compte_test(projet)
        )
        session.compte = compte
        session.save(update_fields=["compte"])
        _statut(session, S.EN_COURS, f"Session démarrée avec le compte {compte.login}"
                + (" (fourni)" if compte.fourni else ""))

        with Navigateur(projet, sur_image=lambda img: emettre_image(session.id, img)) as nav:
            nav.aller(projet.url_base)
            for etape in range(1, max_etapes + 1):
                if _attendre_controle(session, limite) == "arreter":
                    raison = "Arrêtée par le client"
                    break
                if timezone.now() > limite:
                    raison = f"Durée maximale atteinte ({settings.AGENT_MAX_MINUTES} min)"
                    break

                obs = nav.observer()
                emettre_image(session.id, obs.capture_base64)
                page = _enregistrer_page(carte, session, obs)
                for err in nav.prendre_erreurs():
                    emettre(session, E.ERREUR, err)

                consignes = list(
                    session.evenements.filter(type=E.CONSIGNE).values_list("contenu__texte", flat=True)
                )
                contexte = llm.construire_contexte(
                    projet=projet,
                    compte=compte,
                    observation=obs,
                    pages_connues=[f"{p.type_page or '?'} : {p.url}"
                                   for p in carte.pages.only("url", "type_page")],
                    parcours_connus=list(carte.parcours.values_list("nom", flat=True)),
                    historique=historique,
                    consignes=consignes,
                    dernier_email=email_lu,
                    etape=etape,
                    max_etapes=max_etapes,
                )
                decision = llm.decider(contexte, obs.capture_base64)
                emettre(session, E.PENSEE, {"etape": etape, "texte": decision.get("pensee", "")})
                _enregistrer_decision(decision, page, carte, compte, session)

                action = decision.get("action") or {}
                if action.get("type") == "terminer":
                    if decision.get("resume_app"):
                        carte.resume = decision["resume_app"]
                        carte.save(update_fields=["resume", "maj_le"])
                    raison = "Exploration terminée par l'agent"
                    break

                resultat, email = _executer(nav, action, compte, session)
                if email:
                    email_lu = email
                cible = nav.decrire(action["element_id"]) if action.get("element_id") else ""
                emettre(session, E.ACTION, {
                    "etape": etape,
                    "type": action.get("type"),
                    "cible": cible,
                    # le texte contient des marqueurs ({{MOT_DE_PASSE}}), jamais la valeur réelle
                    "texte": action.get("texte") or action.get("url") or action.get("touche") or "",
                    "resultat": resultat,
                })
                historique.append(f"{etape}. {action.get('type')} {cible} "
                                  f"{action.get('texte') or action.get('url') or ''} → {resultat}"[:300])
                session.nb_actions = etape
                session.save(update_fields=["nb_actions"])

        session.statut = S.TERMINEE
        session.resume = raison
    except Exception as exc:
        log.exception("Session %s en échec", session_id)
        session.statut = S.ECHOUEE
        session.erreur = f"{type(exc).__name__} : {exc}"[:1000]
    finally:
        session.fin = timezone.now()
        session.save()
        vider()
        _statut(session, session.statut, session.erreur or session.resume)
