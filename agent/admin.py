from django.contrib import admin

from .models import CarteApp, EvenementSession, PageDecouverte, Parcours, Session


class PageInline(admin.TabularInline):
    model = PageDecouverte
    extra = 0
    fields = ("url", "titre", "type_page", "resume")
    readonly_fields = fields


class ParcoursInline(admin.TabularInline):
    model = Parcours
    extra = 0


@admin.register(CarteApp)
class CarteAppAdmin(admin.ModelAdmin):
    list_display = ("projet", "maj_le")
    inlines = [PageInline, ParcoursInline]


@admin.register(Session)
class SessionAdmin(admin.ModelAdmin):
    list_display = ("id", "projet", "type", "statut", "nb_actions", "debut", "fin")
    list_filter = ("statut", "type")


@admin.register(EvenementSession)
class EvenementSessionAdmin(admin.ModelAdmin):
    list_display = ("session", "type", "horodatage")
    list_filter = ("type",)
