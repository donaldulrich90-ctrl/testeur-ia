from django.contrib import admin

from .models import CompteTest, ProjetCible


@admin.register(ProjetCible)
class ProjetCibleAdmin(admin.ModelAdmin):
    list_display = ("nom", "url_base", "proprietaire", "environnement", "domaine_verifie", "cree_le")
    list_filter = ("environnement", "domaine_verifie")
    search_fields = ("nom", "url_base")
    readonly_fields = ("jeton_verification", "verifie_le")


@admin.register(CompteTest)
class CompteTestAdmin(admin.ModelAdmin):
    list_display = ("email", "projet", "libelle", "statut", "cree_le")
    list_filter = ("statut",)
    exclude = ("mot_de_passe_chiffre",)  # jamais affiché, même aux administrateurs

    def has_add_permission(self, request):
        return False  # les comptes de test sont créés par l'agent
