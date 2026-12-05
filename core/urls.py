from django.urls import path

from . import views

urlpatterns = [
    path("sante/", views.sante, name="sante"),
    path("", views.tableau_de_bord, name="tableau_de_bord"),
    path("projets/nouveau/", views.projet_creer, name="projet_creer"),
    path("projets/<int:pk>/", views.projet_detail, name="projet_detail"),
    path("projets/<int:pk>/verifier/", views.projet_verifier, name="projet_verifier"),
]
