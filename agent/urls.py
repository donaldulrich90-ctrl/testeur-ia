from django.urls import path

from . import views

urlpatterns = [
    path("lancer/<int:projet_pk>/", views.session_lancer, name="session_lancer"),
    path("<int:pk>/", views.session_live, name="session_live"),
    path("captures/<int:pk>/", views.capture_page, name="capture_page"),
]
