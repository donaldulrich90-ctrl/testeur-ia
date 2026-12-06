"""Tests de l'agent : la boucle tourne avec un faux navigateur et une fausse IA,
sans Chromium ni appel réseau, pour vérifier toute la logique de session."""
import shutil
import tempfile
from unittest import mock

from asgiref.sync import sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from core.models import CompteTest, ProjetCible

from . import llm
from .browser import Observation
from .loop import _url_canonique, executer_session
from .models import CarteApp, EvenementSession, Session
from .routing import websocket_urlpatterns

MEDIA_TEMP = tempfile.mkdtemp()
CLE_TEST = Fernet.generate_key().decode()
JPEG = b"\xff\xd8\xff\xe0fausse-image"


class FauxNavigateur:
    """Imite agent.browser.Navigateur : enregistre les actions au lieu de piloter Chromium."""

    instances = []

    def __init__(self, projet, sur_image=None):
        self.projet = projet
        self.actions = []
        self.url = projet.url_base + "/inscription"
        FauxNavigateur.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def aller(self, url):
        self.actions.append(("aller", url))

    def observer(self):
        elements = [
            {"id": 1, "balise": "input", "type": "email", "role": "", "texte": "", "nom": "email",
             "label": "E-mail", "placeholder": "", "aria": "", "href": "", "valeur": "", "coche": None,
             "a_l_ecran": True},
            {"id": 2, "balise": "input", "type": "password", "role": "", "texte": "", "nom": "mdp",
             "label": "Mot de passe", "placeholder": "", "aria": "", "href": "", "valeur": "",
             "coche": None, "a_l_ecran": True},
        ]
        return Observation(url=self.url + "?ref=1#haut", titre="Inscription", elements=elements,
                           texte="Créer un compte", capture=JPEG)

    def prendre_erreurs(self):
        return [{"type": "http", "statut": 500, "url": self.projet.url_base + "/api"}]

    def decrire(self, element_id):
        return f"input n°{element_id}"

    def saisir(self, element_id, texte):
        self.actions.append(("saisir", element_id, texte))

    def cliquer(self, element_id):
        self.actions.append(("cliquer", element_id))


def decisions(*etapes):
    """Fausse IA : renvoie les décisions données, une par appel."""
    file = list(etapes)
    return mock.patch("agent.loop.llm.decider", side_effect=lambda contexte, image: file.pop(0))


SAISIR_EMAIL = {
    "pensee": "Je remplis l'e-mail.",
    "page": {"type": "inscription", "resume": "Création de compte"},
    "action": {"type": "saisir", "element_id": 1, "texte": "{{EMAIL}}"},
}
SAISIR_MDP = {
    "pensee": "Je remplis le mot de passe.",
    "page": {"type": "inscription", "resume": "Création de compte"},
    "action": {"type": "saisir", "element_id": 2, "texte": "{{MOT_DE_PASSE}}"},
    "compte_statut": "cree",
}
TERMINER = {
    "pensee": "J'ai fait le tour.",
    "page": {"type": "inscription", "resume": "Création de compte"},
    "action": {"type": "terminer"},
    "parcours": [{"nom": "Créer un compte", "etapes": ["Inscription", "Confirmation"], "role_requis": ""}],
    "resume_app": "Boutique de glaçons en ligne.",
}


@override_settings(FERNET_KEY=CLE_TEST, MEDIA_ROOT=MEDIA_TEMP, AGENT_MAX_ACTIONS=10, AGENT_MAX_MINUTES=5)
class BoucleAgentTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEMP, ignore_errors=True)

    def setUp(self):
        FauxNavigateur.instances.clear()
        self.user = get_user_model().objects.create_user("donald", password="x")
        self.projet = ProjetCible.objects.create(
            proprietaire=self.user, nom="Boutique", url_base="https://staging.mon-app.com",
            domaine_verifie=True,
        )
        self.session = Session.objects.create(projet=self.projet, lancee_par=self.user)
        patch_nav = mock.patch("agent.loop.Navigateur", FauxNavigateur)
        patch_diff = mock.patch("agent.events._executeur")  # pas de diffusion pendant les tests
        patch_nav.start()
        patch_diff.start()
        self.addCleanup(patch_nav.stop)
        self.addCleanup(patch_diff.stop)

    def test_session_complete(self):
        with decisions(SAISIR_EMAIL, SAISIR_MDP, TERMINER):
            executer_session(self.session.pk)

        self.session.refresh_from_db()
        self.assertEqual(self.session.statut, Session.Statut.TERMINEE)
        self.assertEqual(self.session.nb_actions, 2)
        self.assertEqual(self.session.resume, "Exploration terminée par l'agent")

        compte = self.session.compte
        self.assertEqual(compte.statut, CompteTest.Statut.CREE)
        nav = FauxNavigateur.instances[0]
        # les marqueurs sont remplacés par les vraies valeurs au moment de saisir
        self.assertIn(("saisir", 1, compte.email), nav.actions)
        self.assertIn(("saisir", 2, compte.mot_de_passe), nav.actions)

        carte = CarteApp.objects.get(projet=self.projet)
        self.assertEqual(carte.resume, "Boutique de glaçons en ligne.")
        page = carte.pages.get()
        self.assertEqual(page.url, "https://staging.mon-app.com/inscription")  # sans ?ref ni #ancre
        self.assertEqual(page.type_page, "inscription")
        self.assertTrue(page.capture.name)
        self.assertEqual(carte.parcours.get().etapes, ["Inscription", "Confirmation"])

    def test_compte_fourni_utilise_pour_se_connecter(self):
        fourni = CompteTest(projet=self.projet, fourni=True, libelle="société minière", identifiant="demo.mine")
        fourni.mot_de_passe = "Demo-Guidex-2026"
        fourni.save()
        connexion = {
            "pensee": "Je me connecte avec le compte fourni.",
            "page": {"type": "connexion", "resume": "Connexion"},
            "action": {"type": "saisir", "element_id": 1, "texte": "{{IDENTIFIANT}}"},
        }
        with decisions(connexion, SAISIR_MDP, TERMINER) as decider:
            executer_session(self.session.pk)

        self.session.refresh_from_db()
        self.assertEqual(self.session.compte, fourni)
        self.assertEqual(CompteTest.objects.count(), 1)  # aucun compte fictif créé
        nav = FauxNavigateur.instances[0]
        self.assertIn(("saisir", 1, "demo.mine"), nav.actions)
        self.assertIn(("saisir", 2, "Demo-Guidex-2026"), nav.actions)
        contexte_envoye = decider.call_args_list[0].args[0]
        self.assertIn('"mode_d_acces": "compte_fourni"', contexte_envoye)
        self.assertNotIn("Demo-Guidex-2026", contexte_envoye)

    def test_le_mot_de_passe_ne_fuit_jamais_dans_le_journal(self):
        with decisions(SAISIR_EMAIL, SAISIR_MDP, TERMINER):
            executer_session(self.session.pk)
        mdp = Session.objects.get(pk=self.session.pk).compte.mot_de_passe
        for evt in EvenementSession.objects.filter(session=self.session):
            self.assertNotIn(mdp, str(evt.contenu))
        actions = EvenementSession.objects.filter(session=self.session, type="agent.action")
        self.assertIn("{{MOT_DE_PASSE}}", [a.contenu["texte"] for a in actions])

    def test_erreurs_navigateur_journalisees(self):
        with decisions(TERMINER):
            executer_session(self.session.pk)
        erreur = EvenementSession.objects.get(session=self.session, type="browser.error")
        self.assertEqual(erreur.contenu["statut"], 500)

    def test_domaine_non_verifie_refuse(self):
        self.projet.domaine_verifie = False
        self.projet.save()
        with decisions() as decider:
            executer_session(self.session.pk)
        self.session.refresh_from_db()
        self.assertEqual(self.session.statut, Session.Statut.ECHOUEE)
        self.assertFalse(decider.called)
        self.assertEqual(FauxNavigateur.instances, [])

    def test_arret_avant_demarrage(self):
        Session.objects.filter(pk=self.session.pk).update(statut=Session.Statut.ARRET_DEMANDE)
        executer_session(self.session.pk)
        self.session.refresh_from_db()
        self.assertEqual(self.session.statut, Session.Statut.TERMINEE)
        self.assertEqual(FauxNavigateur.instances, [])

    def test_limite_d_actions(self):
        with override_settings(AGENT_MAX_ACTIONS=2), decisions(SAISIR_EMAIL, SAISIR_EMAIL):
            executer_session(self.session.pk)
        self.session.refresh_from_db()
        self.assertEqual(self.session.statut, Session.Statut.TERMINEE)
        self.assertIn("maximal", self.session.resume)

    def test_erreur_ia_met_la_session_en_echec(self):
        with mock.patch("agent.loop.llm.decider", side_effect=RuntimeError("API indisponible")):
            executer_session(self.session.pk)
        self.session.refresh_from_db()
        self.assertEqual(self.session.statut, Session.Statut.ECHOUEE)
        self.assertIn("API indisponible", self.session.erreur)
        self.assertIsNotNone(self.session.fin)


class OutilsTests(TestCase):
    def test_url_canonique(self):
        self.assertEqual(_url_canonique("https://a.com/x/?p=1#h"), "https://a.com/x")
        self.assertEqual(_url_canonique("https://a.com"), "https://a.com/")

    @override_settings(FERNET_KEY=CLE_TEST)
    def test_contexte_ia_sans_mot_de_passe(self):
        user = get_user_model().objects.create_user("donald", password="x")
        projet = ProjetCible.objects.create(proprietaire=user, nom="B", url_base="https://a.com")
        compte = CompteTest(projet=projet, prenom="Awa", nom="Testeur", email="awa@test.bf")
        compte.mot_de_passe = "Secret-123456789"
        compte.save()
        obs = FauxNavigateur(projet).observer()
        texte = llm.construire_contexte(
            projet=projet, compte=compte, observation=obs, pages_connues=[], parcours_connus=[],
            historique=[], consignes=[], dernier_email=None, etape=1, max_etapes=10,
        )
        self.assertNotIn("Secret-123456789", texte)
        self.assertIn("{{MOT_DE_PASSE}}", texte)
        self.assertIn("[1] input", texte)


class LancementTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("donald", password="x")
        self.projet = ProjetCible.objects.create(proprietaire=self.user, nom="B", url_base="https://a.com")
        self.client.force_login(self.user)

    @mock.patch("agent.views.lancer_session")
    def test_refus_si_domaine_non_verifie(self, tache):
        rep = self.client.post(reverse("session_lancer", args=[self.projet.pk]))
        self.assertRedirects(rep, reverse("projet_detail", args=[self.projet.pk]))
        self.assertFalse(Session.objects.exists())
        tache.delay.assert_not_called()

    @mock.patch("agent.events._executeur")
    @mock.patch("agent.views.lancer_session")
    def test_lancement(self, tache, _diffusion):
        self.projet.domaine_verifie = True
        self.projet.save()
        rep = self.client.post(reverse("session_lancer", args=[self.projet.pk]), {"consigne": "Teste le panier"})
        session = Session.objects.get()
        self.assertRedirects(rep, reverse("session_live", args=[session.pk]))
        tache.delay.assert_called_once_with(session.pk)
        self.assertEqual(session.evenements.get().contenu["texte"], "Teste le panier")
        self.assertContains(self.client.get(reverse("session_live", args=[session.pk])), "Journal de l")

    @override_settings(FERNET_KEY=CLE_TEST)
    def test_enregistrer_un_compte_fourni(self):
        rep = self.client.post(reverse("compte_fourni_ajouter", args=[self.projet.pk]), {
            "libelle": "société minière", "identifiants": "demo.mine", "mot_de_passe": "Demo-Guidex-2026",
        })
        self.assertRedirects(rep, reverse("projet_detail", args=[self.projet.pk]))
        compte = CompteTest.objects.get()
        self.assertTrue(compte.fourni)
        self.assertEqual(compte.login, "demo.mine")
        self.assertNotIn("Demo-Guidex-2026", compte.mot_de_passe_chiffre)
        self.assertEqual(compte.mot_de_passe, "Demo-Guidex-2026")
        page = self.client.get(reverse("projet_detail", args=[self.projet.pk]))
        self.assertContains(page, "demo.mine")
        self.assertNotContains(page, "Demo-Guidex-2026")

    @override_settings(FERNET_KEY=CLE_TEST)
    def test_enregistrer_plusieurs_comptes_d_un_coup(self):
        CompteTest.objects.create(projet=self.projet, fourni=True, identifiant="demo.mine", libelle="ancien")
        self.client.post(reverse("compte_fourni_ajouter", args=[self.projet.pk]), {
            "libelle": "utilisateur", "mot_de_passe": "Demo-Guidex-2026",
            "identifiants": "demo.mine : société minière\ndemo.securite: sécurité\n\ndemo.douanes\ndemo.mine",
        })
        comptes = {c.identifiant: c for c in CompteTest.objects.all()}
        self.assertEqual(set(comptes), {"demo.mine", "demo.securite", "demo.douanes"})
        self.assertEqual(comptes["demo.mine"].libelle, "société minière")  # mis à jour, pas dupliqué
        self.assertEqual(comptes["demo.securite"].libelle, "sécurité")
        self.assertEqual(comptes["demo.douanes"].libelle, "utilisateur")
        self.assertTrue(all(c.fourni and c.mot_de_passe == "Demo-Guidex-2026" for c in comptes.values()))

    def test_identifiant_avec_espace_refuse(self):
        self.client.post(reverse("compte_fourni_ajouter", args=[self.projet.pk]), {
            "libelle": "x", "mot_de_passe": "Demo-Guidex-2026", "identifiants": "demo mine",
        })
        self.assertFalse(CompteTest.objects.exists())

    @mock.patch("agent.events._executeur")
    @mock.patch("agent.views.lancer_session")
    def test_lancer_avec_tous_les_comptes(self, tache, _diffusion):
        self.projet.domaine_verifie = True
        self.projet.save()
        a = CompteTest.objects.create(projet=self.projet, fourni=True, identifiant="demo.a")
        b = CompteTest.objects.create(projet=self.projet, fourni=True, identifiant="demo.b")
        CompteTest.objects.create(projet=self.projet, email="cree@test.bf")  # créé par l'agent : ignoré
        self.client.post(reverse("session_lancer", args=[self.projet.pk]), {"tous": "1", "consigne": "Tout"})
        sessions = list(Session.objects.order_by("pk"))
        self.assertEqual([s.compte for s in sessions], [a, b])
        self.assertEqual(tache.delay.call_count, 2)
        self.assertTrue(all(s.evenements.filter(contenu__texte="Tout").exists() for s in sessions))

    @mock.patch("agent.events._executeur")
    @mock.patch("agent.views.lancer_session")
    def test_lancer_avec_un_compte_choisi(self, tache, _diffusion):
        self.projet.domaine_verifie = True
        self.projet.save()
        a = CompteTest.objects.create(projet=self.projet, fourni=True, identifiant="demo.a")
        CompteTest.objects.create(projet=self.projet, fourni=True, identifiant="demo.b")
        self.client.post(reverse("session_lancer", args=[self.projet.pk]), {"compte": a.pk})
        self.assertEqual(Session.objects.get().compte, a)
        page = self.client.get(reverse("projet_detail", args=[self.projet.pk]))
        self.assertContains(page, "Tester avec les 2 comptes")

    @mock.patch("agent.views.lancer_session")
    def test_une_seule_session_active(self, tache):
        self.projet.domaine_verifie = True
        self.projet.save()
        existante = Session.objects.create(projet=self.projet, statut=Session.Statut.EN_COURS)
        rep = self.client.post(reverse("session_lancer", args=[self.projet.pk]))
        self.assertRedirects(rep, reverse("session_live", args=[existante.pk]))
        tache.delay.assert_not_called()


class WebSocketTests(TransactionTestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("donald", password="x")
        self.autre = get_user_model().objects.create_user("autre", password="x")
        projet = ProjetCible.objects.create(proprietaire=self.user, nom="B", url_base="https://a.com")
        self.session = Session.objects.create(projet=projet, statut=Session.Statut.EN_COURS)

    def _client(self, user):
        communicateur = WebsocketCommunicator(URLRouter(websocket_urlpatterns), f"/ws/sessions/{self.session.pk}/")
        communicateur.scope["user"] = user
        return communicateur

    async def test_proprietaire_recoit_l_historique_et_peut_mettre_en_pause(self):
        ws = self._client(self.user)
        connecte, _ = await ws.connect()
        self.assertTrue(connecte)
        historique = await ws.receive_json_from(timeout=5)
        self.assertEqual(historique["type"], "history")
        self.assertEqual(historique["contenu"]["statut"], "en_cours")

        await ws.send_json_to({"cmd": "pause"})
        message = await ws.receive_json_from(timeout=5)
        self.assertEqual(message["type"], "session.status")
        self.assertEqual(message["contenu"]["statut"], "en_pause")
        statut = await sync_to_async(lambda: Session.objects.get(pk=self.session.pk).statut)()
        self.assertEqual(statut, "en_pause")
        await ws.disconnect()

    async def test_autre_utilisateur_refuse(self):
        ws = self._client(self.autre)
        connecte, _ = await ws.connect()
        self.assertFalse(connecte)


class DeciderTests(TestCase):
    """L'appel au modèle : choix d'outil libre et rappel si le modèle répond en texte."""

    @staticmethod
    def _reponse(*blocs):
        return mock.Mock(content=list(blocs))

    def _client(self, *reponses):
        client = mock.Mock()
        client.messages.create.side_effect = list(reponses)
        return client

    def test_choix_d_outil_libre_et_action_renvoyee(self):
        outil = mock.Mock(type="tool_use", input={"action": "terminer"})
        outil.name = "agir"
        client = self._client(self._reponse(outil))
        with mock.patch("agent.llm._client_ia", return_value=client):
            self.assertEqual(llm.decider("contexte", "aW1n"), {"action": "terminer"})
        appel = client.messages.create.call_args.kwargs
        self.assertEqual(appel["tool_choice"], {"type": "auto"})

    def test_rappel_si_le_modele_repond_en_texte(self):
        texte = mock.Mock(type="text", text="Je vais me connecter.")
        outil = mock.Mock(type="tool_use", input={"action": "cliquer", "element": 3})
        outil.name = "agir"
        client = self._client(self._reponse(texte), self._reponse(outil))
        with mock.patch("agent.llm._client_ia", return_value=client):
            self.assertEqual(llm.decider("contexte", "aW1n")["action"], "cliquer")
        second = client.messages.create.call_args_list[1].kwargs["messages"]
        self.assertEqual(second[-1]["content"], llm.RAPPEL_OUTIL)

    def test_erreur_si_toujours_pas_d_action(self):
        texte = mock.Mock(type="text", text="...")
        client = self._client(self._reponse(texte), self._reponse(texte))
        with mock.patch("agent.llm._client_ia", return_value=client):
            with self.assertRaises(RuntimeError):
                llm.decider("contexte", "aW1n")


class BoucleTests(TestCase):
    def test_pas_d_alerte_sur_un_parcours_normal(self):
        historique = ["1. cliquer a « Dossiers » → ok", "2. cliquer a « 000002 » → ok", "3. defiler  bas → ok"]
        self.assertEqual(llm.detecter_boucle(historique), "")

    def test_meme_action_repetee(self):
        historique = [f"{i}. cliquer a « Préparer » → ok" for i in range(1, 4)]
        self.assertIn("3 fois la même action", llm.detecter_boucle(historique))

    def test_defilements_a_la_chaine(self):
        historique = ["1. defiler  bas → ok", "2. defiler  haut → ok", "3. cliquer a « X » → ok",
                      "4. defiler  bas → ok", "5. defiler  haut → ok"]
        self.assertIn("défilements", llm.detecter_boucle(historique))

    def test_l_alerte_arrive_dans_le_contexte(self):
        user = get_user_model().objects.create_user("d", password="x")
        projet = ProjetCible.objects.create(proprietaire=user, nom="B", url_base="https://a.com")
        compte = CompteTest.objects.create(projet=projet, fourni=True, identifiant="demo.a")
        obs = Observation(url="https://a.com/", titre="T", texte="", elements=[], capture=b"")
        texte = llm.construire_contexte(
            projet=projet, compte=compte, observation=obs, pages_connues=[], parcours_connus=[],
            historique=[f"{i}. defiler  bas → ok" for i in range(1, 6)], consignes=[],
            dernier_email=None, etape=6, max_etapes=60,
        )
        self.assertIn("alerte_boucle", texte)
