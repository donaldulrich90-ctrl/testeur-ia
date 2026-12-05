"""WebSocket de suivi en direct : /ws/sessions/<id>/

Serveur → navigateur : historique à la connexion, puis chaque événement de l'agent.
Navigateur → serveur : {"cmd": "pause" | "reprendre" | "arreter"} ou {"cmd": "consigne", "texte": "..."}.
"""
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .events import emettre, groupe
from .models import EvenementSession, Session

S = Session.Statut

TRANSITIONS = {
    # commande : (statuts de départ acceptés, statut d'arrivée, libellé)
    "pause": ((S.EN_COURS,), S.EN_PAUSE, "Session mise en pause"),
    "reprendre": ((S.EN_PAUSE,), S.EN_COURS, "Session reprise"),
    "arreter": ((S.EN_ATTENTE, S.EN_COURS, S.EN_PAUSE), S.ARRET_DEMANDE, "Arrêt demandé"),
}


class SuiviSessionConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.session_id = int(self.scope["url_route"]["kwargs"]["session_id"])
        user = self.scope.get("user")
        if not user or not user.is_authenticated or not await self._autorise(user):
            await self.close(code=4403)
            return
        self.groupe = groupe(self.session_id)
        await self.channel_layer.group_add(self.groupe, self.channel_name)
        await self.accept()
        await self.send_json({"type": "history", "contenu": await self._historique()})

    async def disconnect(self, code):
        if hasattr(self, "groupe"):
            await self.channel_layer.group_discard(self.groupe, self.channel_name)

    async def receive_json(self, data, **kwargs):
        cmd = data.get("cmd")
        if cmd in TRANSITIONS:
            await self._commande(cmd)
        elif cmd == "consigne":
            texte = str(data.get("texte", "")).strip()[:500]
            if texte:
                await self._consigne(texte)

    async def agent_event(self, event):
        await self.send_json(event["message"])

    # --- accès base de données -------------------------------------------
    @database_sync_to_async
    def _autorise(self, user) -> bool:
        return Session.objects.filter(pk=self.session_id, projet__proprietaire=user).exists()

    @database_sync_to_async
    def _historique(self) -> dict:
        session = Session.objects.get(pk=self.session_id)
        evenements = list(session.evenements.order_by("-id")[:300])[::-1]
        return {
            "statut": session.statut,
            "statut_libelle": session.get_statut_display(),
            "evenements": [e.en_message() for e in evenements],
        }

    @database_sync_to_async
    def _commande(self, cmd: str):
        depart, arrivee, libelle = TRANSITIONS[cmd]
        if Session.objects.filter(pk=self.session_id, statut__in=depart).update(statut=arrivee):
            session = Session.objects.get(pk=self.session_id)
            emettre(session, EvenementSession.Type.STATUT, {"statut": arrivee, "libelle": libelle})

    @database_sync_to_async
    def _consigne(self, texte: str):
        session = Session.objects.get(pk=self.session_id)
        if session.active:
            emettre(session, EvenementSession.Type.CONSIGNE,
                    {"texte": texte, "auteur": self.scope["user"].get_username()})
