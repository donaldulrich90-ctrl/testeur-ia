"""Décision de l'agent : à chaque étape, le modèle d'IA reçoit la capture d'écran
et une description compacte de la page, puis choisit UNE action via l'outil `agir`.

Les secrets du compte de test ne sont jamais envoyés au modèle : il écrit des
marqueurs ({{EMAIL}}, {{MOT_DE_PASSE}}…) que la boucle remplace au moment de saisir.
"""
import json
import logging

import anthropic
from django.conf import settings

log = logging.getLogger(__name__)

TYPES_PAGE = [
    "accueil", "connexion", "inscription", "confirmation", "tableau_de_bord", "liste",
    "detail", "formulaire", "parametres", "profil", "paiement", "erreur", "autre",
]
TYPES_ACTION = [
    "cliquer", "saisir", "touche", "aller_a", "defiler", "lire_email", "attendre", "terminer",
]

OUTIL_AGIR = {
    "name": "agir",
    "description": "Décrit la page actuelle et choisit la prochaine action unique de l'agent testeur.",
    "input_schema": {
        "type": "object",
        "properties": {
            "pensee": {
                "type": "string",
                "description": "Une ou deux phrases en français : ce que tu comprends et pourquoi cette action.",
            },
            "page": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": TYPES_PAGE},
                    "resume": {"type": "string", "description": "À quoi sert cette page, en une phrase."},
                },
                "required": ["type", "resume"],
            },
            "action": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": TYPES_ACTION},
                    "element_id": {"type": "integer", "description": "Numéro [n] de l'élément visé."},
                    "texte": {"type": "string", "description": "Texte à saisir (marqueurs autorisés)."},
                    "url": {"type": "string", "description": "Pour aller_a : URL dans le périmètre."},
                    "touche": {"type": "string", "description": "Pour touche : Enter, Tab, Escape…"},
                },
                "required": ["type"],
            },
            "compte_statut": {
                "type": "string",
                "enum": ["cree", "confirme", "bloque"],
                "description": "À renseigner quand l'état du compte de test change.",
            },
            "parcours": {
                "type": "array",
                "description": "Parcours métier identifiés ou complétés depuis la dernière étape.",
                "items": {
                    "type": "object",
                    "properties": {
                        "nom": {"type": "string"},
                        "etapes": {"type": "array", "items": {"type": "string"}},
                        "role_requis": {"type": "string"},
                    },
                    "required": ["nom", "etapes"],
                },
            },
            "resume_app": {
                "type": "string",
                "description": "Avec terminer : résumé fonctionnel de l'application (10 lignes max).",
            },
        },
        "required": ["pensee", "page", "action"],
    },
}

SYSTEME = """Tu es un testeur QA expérimenté qui découvre une application web pour la première fois.
Ta mission dans cette session d'EXPLORATION :
1. Entrer dans l'application selon le « mode_d_acces » du contexte :
   - « inscription » : crée un compte avec l'identité fournie (page d'inscription) ;
   - « compte_fourni » : le compte EXISTE déjà, ne crée aucun compte ; va sur la page de connexion
     et connecte-toi avec {{IDENTIFIANT}} et {{MOT_DE_PASSE}}.
   Utilise UNIQUEMENT ces marqueurs pour l'identité : {{PRENOM}}, {{NOM}}, {{NOM_COMPLET}}, {{EMAIL}},
   {{IDENTIFIANT}}, {{MOT_DE_PASSE}}. Ne les invente jamais toi-même.
2. Si l'app demande de confirmer l'adresse e-mail : action lire_email, puis aller_a le lien de confirmation.
3. Si l'app impose de changer le mot de passe ou une double authentification que tu ne peux pas
   franchir : mets compte_statut à « bloque » et termine en l'expliquant.
4. Explorer méthodiquement : chaque menu, onglet, liste et page de détail, pour comprendre à quoi sert
   l'application et quels sont ses parcours métier (ex. « créer une commande »). Note-les dans `parcours`.
5. Choisir `terminer` quand l'essentiel est exploré, ou si tu es bloqué ; donne alors `resume_app`.

Règles impératives :
- Réponds TOUJOURS en appelant l'outil agir, jamais par du texte seul.
- Une seule action par réponse, sur un élément [n] de la dernière observation.
- Reste dans le périmètre autorisé ; n'utilise aller_a que pour une URL de ce périmètre.
- Aucune action irréversible ou ayant un effet réel : pas de suppression de données, pas de paiement,
  pas d'envoi de message ou d'invitation à de vraies personnes, sauf si les consignes du client l'autorisent.
- CAPTCHA ou vérification anti-robot : ne tente pas de la contourner. Mets compte_statut à « bloque » et termine.
- Dans un formulaire, remplis les champs obligatoires avec des données plausibles et cohérentes.
- Évite de répéter une action qui a déjà échoué ; si une page n'apporte rien de nouveau, passe à une autre.
- Vérifie une fois chaque action effectuée, pas davantage : une vérification réussie est acquise, ne la refais pas.
- Si le contexte contient « alerte_boucle », obéis-y : change immédiatement d'approche.
- Avant de signaler une anomalie, assure-toi que tu compares bien le même objet (même référence,
  même dossier) et qu'il ne s'agit pas d'un refus normal de l'application (stock insuffisant,
  droit manquant, champ obligatoire) : un refus justifié et clairement expliqué est un comportement correct.
- Les consignes du client et ses consignes en direct sont prioritaires sur ton plan.
- Écris `pensee` en français, de façon concise : elle est affichée en direct au client."""


def _ligne_element(e: dict) -> str:
    parties = [f"[{e['id']}] {e['balise']}"]
    for cle in ("type", "role", "nom"):
        if e.get(cle):
            parties.append(f"{cle}={e[cle]}")
    for cle in ("texte", "label", "aria", "placeholder", "valeur"):
        if e.get(cle):
            parties.append(f'{cle}="{e[cle]}"')
    if e.get("href"):
        parties.append(f"href={e['href'][:80]}")
    if e.get("coche") is not None:
        parties.append("coché" if e["coche"] else "non coché")
    if not e.get("a_l_ecran"):
        parties.append("(hors écran)")
    return " ".join(parties)


def _sans_numero(ligne: str) -> str:
    numero, point, reste = ligne.partition(". ")
    return reste if point and numero.isdigit() else ligne


def detecter_boucle(historique) -> str:
    """Repère un agent qui tourne en rond (même action répétée, défilements à la chaîne)
    et renvoie l'alerte à lui montrer ; chaîne vide sinon."""
    recentes = [_sans_numero(l) for l in list(historique)[-6:]]
    if not recentes:
        return ""
    plus_frequente = max(set(recentes), key=recentes.count)
    if recentes.count(plus_frequente) >= 3:
        return (f"Tu as fait {recentes.count(plus_frequente)} fois la même action ({plus_frequente[:120]}) "
                "sans progrès. Change d'approche : autre page, autre parcours, ou termine ce parcours "
                "en notant ce qui bloque.")
    defilements = sum(1 for l in recentes if l.startswith("defiler"))
    if defilements >= 4:
        return (f"{defilements} défilements sur tes 6 dernières actions : ce que tu cherches n'est "
                "probablement pas sur cette page. Utilise les éléments déjà listés ou passe à autre chose.")
    return ""


def construire_contexte(*, projet, compte, observation, pages_connues, parcours_connus,
                        historique, consignes, dernier_email, etape, max_etapes) -> str:
    blocs = {
        "application": {"url": projet.url_base, "domaines_autorises": projet.liste_domaines()},
        "consignes_du_client": projet.instructions or "aucune",
        "consignes_en_direct": consignes or "aucune",
        "mode_d_acces": "compte_fourni" if compte.fourni else "inscription",
        "identite_de_test": {
            "role_vise": compte.libelle,
            "identifiant": compte.login,
            "prenom": compte.prenom,
            "nom": compte.nom,
            "email": compte.email,
            "mot_de_passe": "utilise le marqueur {{MOT_DE_PASSE}}",
            "statut_du_compte": compte.get_statut_display(),
        },
        "progression": f"étape {etape} sur {max_etapes} maximum",
        "pages_deja_connues": pages_connues[-40:],
        "parcours_deja_identifies": parcours_connus,
        "dernieres_actions": list(historique),
    }
    if dernier_email:
        blocs["dernier_email_recu"] = dernier_email
    alerte = detecter_boucle(historique)
    if alerte:
        blocs["alerte_boucle"] = alerte
    elements = "\n".join(_ligne_element(e) for e in observation.elements) or "(aucun élément interactif)"
    return (
        "CONTEXTE\n" + json.dumps(blocs, ensure_ascii=False, indent=1)
        + f"\n\nPAGE ACTUELLE\nURL : {observation.url}\nTitre : {observation.titre}"
        + f"\n\nÉLÉMENTS INTERACTIFS\n{elements}"
        + f"\n\nTEXTE VISIBLE (extrait)\n{observation.texte}"
    )


_client = None


def _client_ia():
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, max_retries=3, timeout=90)
    return _client


RAPPEL_OUTIL = "Réponds uniquement en appelant l'outil agir, avec une seule action."


def _action(reponse):
    for bloc in reponse.content:
        if bloc.type == "tool_use" and bloc.name == "agir":
            return bloc.input
    return None


def decider(contexte: str, capture_base64: str) -> dict:
    """Demande au modèle la prochaine action.

    Les modèles récents refusent un outil imposé (tool_choice "tool" ou "any") :
    on laisse le choix au modèle ("auto"), la consigne système exige l'outil, et
    s'il répond en texte on le lui rappelle une fois.
    """
    messages = [
        {
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": "image/jpeg", "data": capture_base64},
                },
                {"type": "text", "text": contexte},
            ],
        }
    ]
    client = _client_ia()
    for essai in range(2):
        reponse = client.messages.create(
            model=settings.AGENT_MODELE_IA,
            max_tokens=1500,
            system=SYSTEME,
            tools=[OUTIL_AGIR],
            tool_choice={"type": "auto"},
            messages=messages,
        )
        action = _action(reponse)
        if action is not None:
            return action
        texte = " ".join(b.text for b in reponse.content if b.type == "text").strip()
        messages = messages + [
            {"role": "assistant", "content": texte or "(pas d'action)"},
            {"role": "user", "content": RAPPEL_OUTIL},
        ]
    raise RuntimeError("Le modèle n'a pas renvoyé d'action")
