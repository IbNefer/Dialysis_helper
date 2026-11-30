"""Migración de datos.

1. Cada ClinicalThresholds pasa a AlertParams v1.0 del mismo paciente (mismos valores; los vacíos
   siguen usando el valor por defecto del sistema).
2. El estado del flujo del equipo se calcula desde las fechas que ya existían:
   atendida_en → "atendida"; el resto queda "nueva". `leida_en` se conserva como la lectura del
   paciente en la app (antes también la marcaba el doctor; no se puede distinguir).
"""

from django.db import migrations

FIELD_MAP = {
    "sistolica_max": "presion_alta_max",
    "sistolica_min": "presion_alta_min",
    "diastolica_max": "presion_baja_max",
    "diastolica_min": "presion_baja_min",
    "temperatura_max_c": "temperatura_max_c",
    "peso_min_kg": "peso_min_kg",
    "peso_max_kg": "peso_max_kg",
    "glucosa_min": "glucosa_min",
    "glucosa_max": "glucosa_max",
    "balance_min_ml": "balance_min_ml",
}


def forwards(apps, schema_editor):
    ClinicalThresholds = apps.get_model("clinical", "ClinicalThresholds")
    AlertParams = apps.get_model("clinical", "AlertParams")
    Alert = apps.get_model("clinical", "Alert")

    for old in ClinicalThresholds.objects.all():
        if AlertParams.objects.filter(paciente_id=old.paciente_id).exists():
            continue
        params = AlertParams.objects.create(
            paciente_id=old.paciente_id,
            version_mayor=1,
            version_menor=0,
            creado_por_id=old.actualizado_por_id,
            **{new: getattr(old, legacy) for legacy, new in FIELD_MAP.items()},
        )
        # Conserva la fecha de la última edición como fecha de la versión 1.0.
        AlertParams.objects.filter(pk=params.pk).update(creado_en=old.actualizado_en)

    Alert.objects.filter(atendida_en__isnull=False).update(estado="atendida")
    Alert.objects.filter(atendida_en__isnull=True).update(estado="nueva")
    Alert.objects.filter(version_regla="").update(version_regla="base")


def backwards(apps, schema_editor):
    AlertParams = apps.get_model("clinical", "AlertParams")
    AlertParams.objects.filter(version_mayor=1, version_menor=0).delete()


class Migration(migrations.Migration):
    dependencies = [("clinical", "0002_alert_params_y_flujo_alertas")]

    operations = [migrations.RunPython(forwards, backwards)]
