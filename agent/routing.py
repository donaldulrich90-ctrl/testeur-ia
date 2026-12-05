from django.urls import path

from .consumers import SuiviSessionConsumer

websocket_urlpatterns = [
    path("ws/sessions/<int:session_id>/", SuiviSessionConsumer.as_asgi()),
]
