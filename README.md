# Testeur IA : phase 1 (MVP « apprendre l'app »)

Plateforme Django où un agent IA s'inscrit dans une application web, l'explore,
en dresse la carte (pages, parcours métier, rôles) et montre tout en direct.

![Tests](../../actions/workflows/tests.yml/badge.svg)

## Mise en ligne sur Coolify

### 1. Préparer les valeurs secrètes

| Variable | Comment l'obtenir |
| --- | --- |
| `SECRET_KEY` | `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `FERNET_KEY` | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `POSTGRES_PASSWORD` | un mot de passe long, sans caractère `@`, `:` ni `/` |
| `ADMIN_USERNAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | ton compte administrateur, créé au premier démarrage |
| `ANTHROPIC_API_KEY` | console.anthropic.com → API Keys |
| `ALLOWED_HOSTS` | le domaine de la plateforme, ex. `testeur.ton-domaine.com` |
| `CSRF_TRUSTED_ORIGINS` | le même avec https, ex. `https://testeur.ton-domaine.com` |
| `TEST_EMAIL_DOMAIN` | domaine des e-mails des comptes de test, ex. `test.ton-domaine.com` |

Garde `FERNET_KEY` en lieu sûr : si elle change, les mots de passe des comptes de test déjà créés deviennent illisibles.

### 2. Créer la ressource

1. Coolify → ton projet → **New Resource** → **Docker Compose** (dépôt GitHub).
2. Choisir ce dépôt, branche `main`, fichier `docker-compose.yml`.
3. Onglet **Environment Variables** : Coolify y liste toutes les variables ; saisir les valeurs ci-dessus.
4. Service **web** : attribuer le domaine `https://testeur.ton-domaine.com:8000`
   (le `:8000` indique à Coolify le port interne ; l'adresse publique reste en https sans port).
5. **Deploy**. Premier déploiement : 5 à 10 minutes (l'image contient Chromium).

### 3. Vérifier

- `https://testeur.ton-domaine.com/sante/` répond `ok`.
- Se connecter avec `ADMIN_USERNAME` / `ADMIN_PASSWORD`.
- Déclarer une de tes apps de staging, publier le fichier de vérification, lancer une session.

### 4. Recevoir les e-mails de confirmation

Les comptes de test ont des adresses `@TEST_EMAIL_DOMAIN`. Pour que les e-mails des
applications testées arrivent dans Mailpit :

- DNS : enregistrement **A** `mail.ton-domaine.com` → IP du VPS, puis **MX** de `test.ton-domaine.com` → `mail.ton-domaine.com` ;
- ouvrir le **port 25** entrant sur le VPS (certains hébergeurs le bloquent, il faut le demander) ;
- variante plus simple pour ton propre staging : configurer le SMTP de l'app testée vers `IP-du-VPS:25`.

## Lancer en local

```bash
cp .env.example .env     # puis remplir les valeurs
docker compose up --build
```

Ajouter `ports: ["8000:8000"]` au service `web` pour ouvrir http://localhost:8000.

## Tests automatiques

GitHub Actions lance à chaque envoi de code (`.github/workflows/tests.yml`) :
vérification Django, migrations à jour, tests, construction de l'image et démarrage de Chromium.

En local : `REDIS_URL=memory FERNET_KEY=<clé> python manage.py test`.

Les tests de l'agent remplacent Chromium et l'IA par des doublures : ils vérifient toute la
logique de session (marqueurs de mot de passe, carte de l'app, limites, erreurs, arrêt) sans
réseau ni coût d'API.

## Organisation du code

| Fonction | Où dans le code |
| --- | --- |
| Projets cibles + preuve de propriété du domaine (fichier ou DNS TXT) | `core/models.py`, `core/verification.py` |
| Comptes de test fictifs, mot de passe chiffré (Fernet) | `core/identites.py`, `core/crypto.py` |
| Lecture des e-mails de confirmation (Mailpit) | `core/mailpit.py` |
| Navigateur isolé par session, blocage hors périmètre, collecte d'erreurs | `agent/browser.py` |
| Décision par l'IA (outil `agir`, une action par étape) | `agent/llm.py` |
| Boucle observer → décider → agir, carte de l'app | `agent/loop.py` |
| Suivi en direct (WebSocket) : écran, journal, pause/arrêt, consignes | `agent/consumers.py`, `templates/agent/session_live.html` |

## Points d'attention

- **Coût IA** : une étape = un appel au modèle avec une capture d'écran. `AGENT_MAX_ACTIONS`
  et `AGENT_MAX_MINUTES` plafonnent le coût d'une session.
- **CAPTCHA** : l'agent ne les contourne pas ; il marque le compte « bloqué » et s'arrête.
- **Mémoire** : un Chromium consomme 300 à 500 Mo. `--concurrency=2` = 2 sessions simultanées au maximum.
- **Isolation** : en phase 1, les navigateurs tournent dans le conteneur `worker`, un contexte
  séparé par session. Un conteneur par session est prévu avant une ouverture au public.

## Prochaines étapes (phase 2)

Génération des cas de test à partir de la carte, exécution, fiches de bugs avec vidéo
(`record_video_dir` de Playwright) et traces, détection automatique des anomalies.
