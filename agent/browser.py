"""Pilotage du navigateur Chromium de l'agent (Playwright, API synchrone).

- Chaque session a son propre navigateur, détruit à la fin.
- Toute navigation hors du périmètre déclaré du projet est bloquée.
- Les erreurs console, JavaScript et HTTP (4xx/5xx) sont collectées.
- Les images de l'écran sont diffusées en direct (screencast CDP).
"""
import base64
import logging
import time
from dataclasses import dataclass, field

from django.conf import settings
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

from core.models import ProjetCible

log = logging.getLogger(__name__)

MAX_ELEMENTS = 150

# Repère les éléments interactifs visibles, leur donne un numéro (data-agent-id)
# et renvoie une description compacte que l'IA peut lire.
JS_ELEMENTS = """
() => {
  const sel = 'a[href], button, input, select, textarea, [role="button"], [role="link"],'
            + ' [role="tab"], [role="menuitem"], [role="checkbox"], [onclick], [contenteditable="true"]';
  document.querySelectorAll('[data-agent-id]').forEach(e => e.removeAttribute('data-agent-id'));
  const sortie = [];
  let n = 0;
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (r.width < 2 || r.height < 2 || st.visibility === 'hidden' || st.display === 'none') continue;
    if ((el.getAttribute('type') || '') === 'hidden') continue;
    if (n >= %d) break;
    n++;
    el.setAttribute('data-agent-id', String(n));
    const type = (el.getAttribute('type') || '').toLowerCase();
    let valeur = '';
    if ('value' in el && el.value) valeur = type === 'password' ? '(rempli)' : String(el.value).slice(0, 60);
    const label = el.labels && el.labels.length ? el.labels[0].innerText : '';
    sortie.push({
      id: n,
      balise: el.tagName.toLowerCase(),
      type: type,
      role: el.getAttribute('role') || '',
      texte: (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 80),
      nom: el.getAttribute('name') || '',
      label: label.trim().replace(/\\s+/g, ' ').slice(0, 80),
      placeholder: el.getAttribute('placeholder') || '',
      aria: el.getAttribute('aria-label') || '',
      href: el.getAttribute('href') || '',
      valeur: valeur,
      coche: (type === 'checkbox' || type === 'radio') ? !!el.checked : null,
      a_l_ecran: r.top < window.innerHeight && r.bottom > 0,
    });
  }
  return sortie;
}
""" % MAX_ELEMENTS

JS_TEXTE = "() => (document.body ? document.body.innerText : '').replace(/\\n{3,}/g, '\\n\\n').slice(0, 3000)"


class HorsPerimetre(Exception):
    """L'agent a tenté d'aller sur un domaine non autorisé."""


@dataclass
class Observation:
    url: str
    titre: str
    elements: list = field(default_factory=list)
    texte: str = ""
    capture: bytes = b""

    @property
    def capture_base64(self) -> str:
        return base64.b64encode(self.capture).decode()


class Navigateur:
    def __init__(self, projet: ProjetCible, sur_image=None):
        self.projet = projet
        self.sur_image = sur_image  # callback(jpeg_base64) pour le flux en direct
        self.erreurs: list[dict] = []
        self.elements: dict[int, dict] = {}
        self._onglets: list = []
        self._derniere_image = 0.0
        self._cdp = None

    # --- cycle de vie --------------------------------------------------------
    def __enter__(self):
        self._pw = sync_playwright().start()
        self.browser = self._pw.chromium.launch(
            headless=settings.AGENT_HEADLESS, args=["--disable-dev-shm-usage"]
        )
        self.context = self.browser.new_context(
            viewport={"width": 1280, "height": 800},
            locale="fr-FR",
            timezone_id=settings.TIME_ZONE,
        )
        self.context.route("**/*", self._garde_perimetre)
        # Playwright n'accepte pas une fonction interne (list.append) comme gestionnaire
        self.context.on("page", self._sur_nouvel_onglet)
        self.page = self.context.new_page()
        self._onglets.clear()  # la page principale n'est pas un onglet « en trop »
        self.page.on("console", self._sur_console)
        self.page.on("pageerror", lambda exc: self._erreur("javascript", texte=str(exc)[:300]))
        self.page.on("response", self._sur_reponse)
        self._demarrer_screencast()
        return self

    def __exit__(self, *exc):
        for fermer in (
            lambda: self._cdp and self._cdp.send("Page.stopScreencast"),
            self.context.close,
            self.browser.close,
            self._pw.stop,
        ):
            try:
                fermer()
            except Exception:
                pass
        return False

    # --- garde-fous et collecte d'erreurs ------------------------------------
    def _sur_nouvel_onglet(self, onglet):
        self._onglets.append(onglet)

    def _garde_perimetre(self, route, request):
        if request.is_navigation_request() and not self.projet.est_autorise(request.url):
            self._erreur("hors_perimetre", url=request.url[:300], texte="Navigation bloquée")
            route.abort("blockedbyclient")
        else:
            route.continue_()

    def _sur_console(self, message):
        if message.type == "error":
            self._erreur("console", texte=message.text[:300])

    def _sur_reponse(self, reponse):
        if reponse.status >= 400 and self.projet.est_autorise(reponse.url):
            self._erreur("http", statut=reponse.status, url=reponse.url[:300])

    def _erreur(self, type_, **details):
        if len(self.erreurs) < 50:
            self.erreurs.append({"type": type_, "url_page": self._url_courante(), **details})

    def _url_courante(self) -> str:
        try:
            return self.page.url
        except Exception:
            return ""

    def prendre_erreurs(self) -> list[dict]:
        erreurs, self.erreurs = self.erreurs, []
        return erreurs

    def _fermer_onglets(self) -> list[str]:
        """Ferme les onglets ouverts par l'app (target=_blank) et renvoie leurs URL."""
        urls = []
        while self._onglets:
            onglet = self._onglets.pop()
            try:
                onglet.wait_for_load_state("domcontentloaded", timeout=5000)
                urls.append(onglet.url)
                onglet.close()
            except Exception:
                pass
        return urls

    # --- flux d'images en direct ---------------------------------------------
    def _demarrer_screencast(self):
        if not self.sur_image:
            return
        try:
            self._cdp = self.context.new_cdp_session(self.page)
            self._cdp.on("Page.screencastFrame", self._sur_image_cdp)
            self._cdp.send(
                "Page.startScreencast",
                {"format": "jpeg", "quality": 55, "maxWidth": 1024, "maxHeight": 640, "everyNthFrame": 2},
            )
        except Exception:
            log.warning("Screencast indisponible : images envoyées après chaque action seulement")
            self._cdp = None

    def _sur_image_cdp(self, params):
        try:
            self._cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
        except Exception:
            pass
        maintenant = time.monotonic()
        if maintenant - self._derniere_image >= 0.4:  # 2 à 3 images par seconde suffisent
            self._derniere_image = maintenant
            self.sur_image(params["data"])

    # --- observation ---------------------------------------------------------
    def observer(self) -> Observation:
        onglets = self._fermer_onglets()
        self._attendre()
        for essai in range(2):
            try:
                elements = self.page.evaluate(JS_ELEMENTS)
                texte = self.page.evaluate(JS_TEXTE)
                break
            except PlaywrightError:  # page en cours de navigation
                if essai:
                    raise
                self.page.wait_for_timeout(1500)
        if onglets:
            texte = f"[Onglets ouverts par l'app puis fermés : {', '.join(onglets)}]\n" + texte
        self.elements = {e["id"]: e for e in elements}
        capture = self.page.screenshot(type="jpeg", quality=60)
        return Observation(
            url=self.page.url, titre=self.page.title(), elements=elements, texte=texte, capture=capture
        )

    def decrire(self, element_id) -> str:
        e = self.elements.get(element_id)
        if not e:
            return f"élément {element_id}"
        nom = e["texte"] or e["label"] or e["aria"] or e["placeholder"] or e["nom"] or e["balise"]
        return f"{e['balise']} « {nom} »"

    # --- actions -------------------------------------------------------------
    def _loc(self, element_id):
        if element_id not in self.elements:
            raise PlaywrightError(f"Élément {element_id} absent de la dernière observation")
        return self.page.locator(f'[data-agent-id="{int(element_id)}"]').first

    def _attendre(self):
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=10000)
            self.page.wait_for_load_state("networkidle", timeout=4000)
        except PlaywrightTimeout:
            pass

    def cliquer(self, element_id):
        loc = self._loc(element_id)
        loc.scroll_into_view_if_needed(timeout=5000)
        loc.click(timeout=8000)
        self._attendre()

    def saisir(self, element_id, texte: str):
        loc = self._loc(element_id)
        e = self.elements[element_id]
        loc.scroll_into_view_if_needed(timeout=5000)
        if e["type"] in ("checkbox", "radio"):
            loc.check(timeout=8000) if texte.lower() not in ("non", "false", "0") else loc.uncheck(timeout=8000)
        elif e["balise"] == "select":
            try:
                loc.select_option(label=texte, timeout=5000)
            except PlaywrightError:
                loc.select_option(value=texte, timeout=5000)
        else:
            loc.fill(texte, timeout=8000)

    def touche(self, nom: str):
        self.page.keyboard.press(nom)
        self._attendre()

    def aller(self, url: str):
        if not self.projet.est_autorise(url):
            raise HorsPerimetre(url)
        self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
        self._attendre()

    def defiler(self):
        self.page.mouse.wheel(0, 700)
        self.page.wait_for_timeout(600)
