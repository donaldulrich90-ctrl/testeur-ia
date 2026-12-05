"""Écriture et diffusion en direct des événements d'une session.

Pendant que Playwright tourne, sa boucle asyncio occupe le fil de l'agent et
`async_to_sync` y est interdit : la diffusion passe alors par un fil dédié avec sa
propre boucle (un seul fil, donc l'ordre des événements est conservé). Ailleurs
(vues, WebSocket), l'envoi est direct.
"""
import asyncio
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from .models import EvenementSession, Session

log = logging.getLogger(__name__)

_executeur = ThreadPoolExecutor(max_workers=1, thread_name_prefix="diffusion")
_boucle = None
_images_en_attente = 0
_verrou = threading.Lock()


def groupe(session_id: int) -> str:
    return f"session_{session_id}"


def _envoyer(session_id: int, message: dict):
    global _boucle
    try:
        couche = get_channel_layer()
        if couche is None:
            return
        if _boucle is None:
            _boucle = asyncio.new_event_loop()
        _boucle.run_until_complete(
            couche.group_send(groupe(session_id), {"type": "agent.event", "message": message})
        )
    except Exception:  # le flux en direct ne doit jamais faire tomber l'agent
        log.exception("Diffusion impossible pour la session %s", session_id)


def _boucle_en_cours() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def diffuser(session_id: int, message: dict):
    """Envoie un message aux navigateurs qui suivent la session (sans l'enregistrer)."""
    if _boucle_en_cours():
        # fil de l'agent pendant que Playwright tourne : async_to_sync interdit ici
        _executeur.submit(_envoyer, session_id, message)
        return
    # vues Django, WebSocket (via database_sync_to_async) et début de session :
    # envoi direct sur la boucle principale
    try:
        couche = get_channel_layer()
        if couche is not None:
            async_to_sync(couche.group_send)(
                groupe(session_id), {"type": "agent.event", "message": message}
            )
    except Exception:
        log.exception("Diffusion impossible pour la session %s", session_id)


def emettre(session: Session, type_: str, contenu: dict) -> EvenementSession:
    """Enregistre l'événement puis le diffuse."""
    evt = EvenementSession.objects.create(session=session, type=type_, contenu=contenu)
    diffuser(session.id, evt.en_message())
    return evt


def _envoyer_image(session_id: int, message: dict):
    global _images_en_attente
    try:
        _envoyer(session_id, message)
    finally:
        with _verrou:
            _images_en_attente -= 1


def emettre_image(session_id: int, jpeg_base64: str):
    """Image du navigateur : diffusée seulement, jamais stockée. Ignorée si le flux est en retard."""
    global _images_en_attente
    with _verrou:
        if _images_en_attente >= 2:
            return
        _images_en_attente += 1
    _executeur.submit(_envoyer_image, session_id, {"type": "browser.frame", "contenu": {"image": jpeg_base64}})


def vider(timeout: float = 5):
    """Attend que les messages en file soient partis (fin de session : statut final en dernier)."""
    try:
        _executeur.submit(lambda: None).result(timeout=timeout)
    except Exception:
        pass
