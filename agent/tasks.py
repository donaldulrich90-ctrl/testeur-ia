from celery import shared_task

from .loop import executer_session

# Note : le worker tourne avec DJANGO_ALLOW_ASYNC_UNSAFE=true (voir docker-compose.yml).
# L'API synchrone de Playwright fait tourner une boucle asyncio dans le fil de l'agent ;
# Django croirait alors être en contexte asynchrone et refuserait l'ORM, alors que tout
# y est réellement synchrone (un seul fil par session).


@shared_task(acks_late=True)
def lancer_session(session_id: int):
    executer_session(session_id)
