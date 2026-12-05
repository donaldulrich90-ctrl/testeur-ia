from unittest import mock

import requests
from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .crypto import chiffrer, dechiffrer
from .identites import creer_compte_test, mot_de_passe_solide
from .models import ProjetCible
from .verification import verifier_domaine

CLE_TEST = Fernet.generate_key().decode()


def creer_projet(proprietaire, **kwargs):
    valeurs = {"nom": "Boutique", "url_base": "https://staging.mon-app.com"}
    valeurs.update(kwargs)
    return ProjetCible.objects.create(proprietaire=proprietaire, **valeurs)


class PerimetreTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("donald", password="x")
        self.projet = creer_projet(self.user, domaines_autorises="api.mon-app.com\n\n cdn.autre.net ")

    def test_domaine_principal_et_sous_domaines(self):
        self.assertTrue(self.projet.est_autorise("https://staging.mon-app.com/connexion"))
        self.assertTrue(self.projet.est_autorise("https://www.staging.mon-app.com/"))

    def test_domaines_supplementaires(self):
        self.assertTrue(self.projet.est_autorise("https://api.mon-app.com/v1"))
        self.assertTrue(self.projet.est_autorise("https://cdn.autre.net/x.js"))

    def test_domaines_refuses(self):
        self.assertFalse(self.projet.est_autorise("https://google.com"))
        # un domaine qui se termine pareil sans être un sous-domaine
        self.assertFalse(self.projet.est_autorise("https://faux-staging.mon-app.com.pirate.io"))
        self.assertFalse(self.projet.est_autorise("https://evilstaging.mon-app.com"))
        self.assertFalse(self.projet.est_autorise("pas une url"))


@override_settings(FERNET_KEY=CLE_TEST, TEST_EMAIL_DOMAIN="test.exemple.bf")
class CompteTestTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("donald", password="x")
        self.projet = creer_projet(self.user)

    def test_chiffrement_aller_retour(self):
        jeton = chiffrer("secret")
        self.assertNotIn("secret", jeton)
        self.assertEqual(dechiffrer(jeton), "secret")

    def test_mot_de_passe_solide(self):
        mdp = mot_de_passe_solide()
        self.assertEqual(len(mdp), 16)
        self.assertTrue(any(c.isupper() for c in mdp))
        self.assertTrue(any(c.islower() for c in mdp))
        self.assertTrue(any(c.isdigit() for c in mdp))

    def test_creation_compte(self):
        compte = creer_compte_test(self.projet)
        self.assertTrue(compte.email.endswith("@test.exemple.bf"))
        self.assertEqual(compte.statut, "prevu")
        compte.refresh_from_db()
        mdp = compte.mot_de_passe
        self.assertNotIn(mdp, compte.mot_de_passe_chiffre)  # stocké chiffré
        self.assertEqual(len(mdp), 16)


class VerificationDomaineTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("donald", password="x")
        self.projet = creer_projet(self.user)

    @mock.patch("core.verification.requests.get")
    def test_par_fichier(self, get):
        get.return_value = mock.Mock(status_code=200, text=self.projet.jeton_verification + "\n")
        self.assertTrue(verifier_domaine(self.projet))
        self.projet.refresh_from_db()
        self.assertTrue(self.projet.domaine_verifie)
        self.assertIsNotNone(self.projet.verifie_le)
        get.assert_called_once()
        self.assertEqual(
            get.call_args.args[0], "https://staging.mon-app.com/.well-known/testeur-verification.txt"
        )

    @mock.patch("core.verification.dns.resolver.resolve", side_effect=Exception("NXDOMAIN"))
    @mock.patch("core.verification.requests.get")
    def test_jeton_absent(self, get, _dns):
        get.return_value = mock.Mock(status_code=200, text="autre chose")
        self.assertFalse(verifier_domaine(self.projet))
        self.projet.refresh_from_db()
        self.assertFalse(self.projet.domaine_verifie)

    @mock.patch("core.verification.dns.resolver.resolve")
    @mock.patch("core.verification.requests.get", side_effect=requests.ConnectionError("hors ligne"))
    def test_par_dns(self, _get, resolve):
        enregistrement = mock.Mock(strings=[f"testeur-verification={self.projet.jeton_verification}".encode()])
        resolve.return_value = [enregistrement]
        self.assertTrue(verifier_domaine(self.projet))


class VuesTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("donald", password="motdepasse")
        self.autre = get_user_model().objects.create_user("autre", password="motdepasse")

    def test_sante(self):
        self.assertEqual(self.client.get(reverse("sante")).status_code, 200)

    def test_connexion_obligatoire(self):
        rep = self.client.get(reverse("tableau_de_bord"))
        self.assertEqual(rep.status_code, 302)
        self.assertIn(reverse("login"), rep["Location"])

    def test_creation_exige_certification(self):
        self.client.force_login(self.user)
        donnees = {"nom": "Boutique", "url_base": "https://staging.mon-app.com", "environnement": "staging"}
        rep = self.client.post(reverse("projet_creer"), donnees)
        self.assertEqual(rep.status_code, 200)  # formulaire réaffiché avec erreur
        self.assertFalse(ProjetCible.objects.exists())

        rep = self.client.post(reverse("projet_creer"), {**donnees, "certification": "on"})
        projet = ProjetCible.objects.get()
        self.assertRedirects(rep, reverse("projet_detail", args=[projet.pk]))
        self.assertEqual(projet.proprietaire, self.user)

    def test_projet_invisible_pour_un_autre_utilisateur(self):
        projet = creer_projet(self.user)
        self.client.force_login(self.autre)
        self.assertEqual(self.client.get(reverse("projet_detail", args=[projet.pk])).status_code, 404)

    def test_page_projet(self):
        projet = creer_projet(self.user)
        self.client.force_login(self.user)
        rep = self.client.get(reverse("projet_detail", args=[projet.pk]))
        self.assertContains(rep, projet.jeton_verification)
        self.assertContains(self.client.get(reverse("tableau_de_bord")), "Boutique")


class PremierCompteTests(TestCase):
    def test_creation_du_gestionnaire_une_seule_fois(self):
        # sans aucun compte, la connexion envoie vers la création du gestionnaire
        self.assertRedirects(self.client.get(reverse("login")), reverse("premier_compte"))
        rep = self.client.post(reverse("premier_compte"), {
            "username": "donald", "password1": "Forage-Bombore-2026", "password2": "Forage-Bombore-2026",
        })
        self.assertRedirects(rep, reverse("tableau_de_bord"))
        gestionnaire = get_user_model().objects.get()
        self.assertTrue(gestionnaire.is_superuser and gestionnaire.is_staff)

        # ensuite, la page n'est plus accessible et la connexion redevient normale
        self.client.logout()
        self.assertRedirects(self.client.get(reverse("premier_compte")), reverse("login"))
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)
        rep = self.client.post(reverse("premier_compte"), {
            "username": "pirate", "password1": "Autre-Mot-2026!", "password2": "Autre-Mot-2026!",
        })
        self.assertEqual(get_user_model().objects.count(), 1)
