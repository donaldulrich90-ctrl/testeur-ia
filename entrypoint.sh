#!/bin/sh
# Démarrage du service web : migrations, compte administrateur, puis serveur ASGI.
set -e

python manage.py migrate --noinput

# Crée l'administrateur au premier démarrage (variables DJANGO_SUPERUSER_*).
# S'il existe déjà, la commande échoue sans conséquence.
if [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
  python manage.py createsuperuser --noinput >/dev/null 2>&1 \
    && echo "Administrateur $DJANGO_SUPERUSER_USERNAME créé" \
    || echo "Administrateur déjà présent"
fi

exec daphne -b 0.0.0.0 -p 8000 --proxy-headers config.asgi:application
