"""Essai réel du navigateur de l'agent (Chromium + Playwright), sans base de données
ni IA. Lancé par l'intégration continue dans l'image Docker de production :
il attrape les erreurs que les tests à doublures ne peuvent pas voir."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("SECRET_KEY", "essai")

import django  # noqa: E402

django.setup()

from agent.browser import Navigateur  # noqa: E402

PAGE = """<html><head><title>Inscription</title></head><body>
<h1>Créer un compte</h1>
<label for=e>E-mail</label><input id=e type=email name=email>
<label for=p>Mot de passe</label><input id=p type=password name=mdp>
<input type=checkbox name=cgu> <select name=pays><option>Burkina Faso</option><option>Mali</option></select>
<a href="https://exemple-hors-perimetre.com/" target="_blank">Lien externe</a>
<button onclick="console.error('erreur volontaire'); document.title='Envoyé'">Créer</button>
</body></html>"""


class ProjetFactice:
    url_base = "https://app.exemple.bf"

    def est_autorise(self, url):
        return url.startswith("https://app.exemple.bf")


images = []
with Navigateur(ProjetFactice(), sur_image=images.append) as nav:
    nav.page.set_content(PAGE)
    obs = nav.observer()
    print("Éléments :", [f"{e['id']}:{e['balise']}" for e in obs.elements])
    par_nom = {e["nom"]: e["id"] for e in obs.elements if e["nom"]}
    nav.saisir(par_nom["email"], "awa@test.bf")
    nav.saisir(par_nom["mdp"], "Secret-123456")
    nav.saisir(par_nom["cgu"], "oui")
    nav.saisir(par_nom["pays"], "Mali")
    bouton = next(e["id"] for e in obs.elements if e["balise"] == "button")
    nav.cliquer(bouton)
    obs2 = nav.observer()
    erreurs = nav.prendre_erreurs()
    try:
        nav.aller("https://exemple-hors-perimetre.com/")
        hors_perimetre_bloque = False
    except Exception as exc:
        hors_perimetre_bloque = type(exc).__name__ == "HorsPerimetre"

assert len(obs.elements) >= 6, obs.elements
assert obs.capture[:2] == b"\xff\xd8", "la capture doit être un JPEG"
assert obs2.titre == "Envoyé", obs2.titre
assert any(e["type"] == "console" for e in erreurs), erreurs
assert hors_perimetre_bloque, "la navigation hors périmètre doit être refusée"
mdp = next(e for e in obs2.elements if e["nom"] == "mdp")
assert mdp["valeur"] == "(rempli)", "un mot de passe ne doit jamais être lu en clair"
print(f"OK : navigateur, saisie, clic, erreurs console, garde-fou de périmètre ({len(images)} images en direct)")
