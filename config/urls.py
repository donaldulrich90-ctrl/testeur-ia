from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from core import views as core_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("connexion/", core_views.connexion, name="login"),
    path("bienvenue/", core_views.premier_compte, name="premier_compte"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="logout"),
    path("sessions/", include("agent.urls")),
    path("", include("core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
