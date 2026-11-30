from django.contrib import admin

from .models import (
    Alert,
    ClinicalThresholds,
    DialysisExchange,
    FluidIntake,
    Prescription,
    Symptom,
    VitalSign,
)

RECORD_SEARCH = ("paciente__usuario__nombre", "paciente__usuario__correo")


@admin.register(DialysisExchange)
class DialysisExchangeAdmin(admin.ModelAdmin):
    list_display = (
        "paciente",
        "fecha_hora",
        "concentracion",
        "volumen_infundido_ml",
        "volumen_drenado_ml",
        "balance_ml",
        "aspecto_efluente",
    )
    list_filter = ("aspecto_efluente", "concentracion")
    search_fields = RECORD_SEARCH
    date_hierarchy = "fecha_hora"


@admin.register(VitalSign)
class VitalSignAdmin(admin.ModelAdmin):
    list_display = (
        "paciente",
        "fecha_hora",
        "peso_kg",
        "presion_sistolica",
        "presion_diastolica",
        "temperatura_c",
    )
    search_fields = RECORD_SEARCH
    date_hierarchy = "fecha_hora"


@admin.register(FluidIntake)
class FluidIntakeAdmin(admin.ModelAdmin):
    list_display = ("paciente", "fecha_hora", "tipo", "cantidad_ml")
    list_filter = ("tipo",)
    search_fields = RECORD_SEARCH


@admin.register(Symptom)
class SymptomAdmin(admin.ModelAdmin):
    list_display = ("paciente", "fecha_hora", "tipo", "intensidad")
    list_filter = ("tipo",)
    search_fields = RECORD_SEARCH


@admin.register(Prescription)
class PrescriptionAdmin(admin.ModelAdmin):
    list_display = ("paciente", "modalidad", "intercambios_por_dia", "volumen_ml", "actualizada_en")
    search_fields = RECORD_SEARCH


@admin.register(ClinicalThresholds)
class ClinicalThresholdsAdmin(admin.ModelAdmin):
    list_display = ("paciente", "actualizado_en")
    search_fields = RECORD_SEARCH


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ("paciente", "severidad", "categoria", "mensaje", "creada_en", "atendida_en")
    list_filter = ("severidad", "categoria")
    search_fields = (*RECORD_SEARCH, "mensaje")
    date_hierarchy = "creada_en"
