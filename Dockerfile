# Image unique pour le serveur web (Daphne) et le worker de l'agent (Celery).
# L'image officielle Playwright contient déjà Chromium et ses dépendances système ;
# sa version doit rester égale à celle de playwright dans requirements.txt.
FROM mcr.microsoft.com/playwright/python:v1.48.0-noble

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

RUN useradd --create-home agent \
    && mkdir -p /app/media /app/staticfiles \
    && chmod +x /app/entrypoint.sh \
    && chown -R agent:agent /app
USER agent

# collectstatic sans les variables de déploiement (Coolify en injecte pendant la construction)
RUN env -i PATH="$PATH" HOME=/home/agent SECRET_KEY=build python manage.py collectstatic --noinput

EXPOSE 8000

CMD ["/app/entrypoint.sh"]
