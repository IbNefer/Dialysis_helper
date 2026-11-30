"""Parámetros de alerta versionados, generación de alertas y flujo del equipo."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.clinical.models import Alert, AlertParams

pytestmark = pytest.mark.django_db


def base(patient):
    return f"/api/clinical/patients/{patient.pk}"


def post_vital(client, patient, minutes_ago=0, **values):
    moment = timezone.now() - timedelta(minutes=minutes_ago)
    response = client.post(
        f"{base(patient)}/vitals/", {"fecha_hora": moment.isoformat(), **values}, format="json"
    )
    assert response.status_code == 201, response.json()
    return response


# --- Versionado -------------------------------------------------------------------------------


def test_cada_guardado_crea_una_version_nueva(client_for, doctor, patient):
    client = client_for(doctor.usuario)
    empty = client.get(f"{base(patient)}/alert-params/").json()
    assert empty["version"] == "base" and empty["vigente"] is None
    assert empty["efectivos"]["presion_alta_max"] == 140

    first = client.put(
        f"{base(patient)}/alert-params/", {"presion_alta_max": 150}, format="json"
    ).json()
    assert first["version"] == "1.0" and first["efectivos"]["presion_alta_max"] == 150

    second = client.patch(
        f"{base(patient)}/alert-params/",
        {"temperatura_max_c": "38.0", "liquidos_activo": True},
        format="json",
    ).json()
    assert second["version"] == "1.1"
    # La versión nueva conserva lo anterior y agrega los cambios.
    assert second["vigente"]["presion_alta_max"] == 150
    assert second["vigente"]["liquidos_activo"] is True

    versions = client.get(f"{base(patient)}/alert-params/versions/").json()
    assert [v["version"] for v in versions["results"]] == ["1.1", "1.0"]
    assert AlertParams.objects.get(paciente=patient, version_menor=0).temperatura_max_c is None


def test_solo_el_equipo_guarda_parametros(client_for, patient, other_doctor, consent):
    url = f"{base(patient)}/alert-params/"
    assert client_for(patient.usuario).put(url, {"presion_alta_max": 150}).status_code == 403
    # Un doctor ajeno ni siquiera ve al paciente.
    assert client_for(other_doctor.usuario).get(url).status_code == 404


def test_parametros_invalidos(client_for, doctor, patient):
    client = client_for(doctor.usuario)
    bad = client.put(
        f"{base(patient)}/alert-params/",
        {"presion_alta_min": 160, "presion_alta_max": 150},
        format="json",
    )
    assert bad.status_code == 400 and "presion_alta_min" in bad.json()
    bad_hours = client.put(
        f"{base(patient)}/alert-params/", {"horarios_recordatorio": ["25:00"]}, format="json"
    )
    assert bad_hours.status_code == 400
    assert not AlertParams.objects.exists()


def test_thresholds_sigue_funcionando_y_versiona(client_for, doctor, patient):
    client = client_for(doctor.usuario)
    saved = client.put(f"{base(patient)}/thresholds/", {"sistolica_max": 160}, format="json")
    assert saved.status_code == 200
    assert (
        saved.json()["sistolica_max"] == 160 and saved.json()["efectivos"]["sistolica_max"] == 160
    )
    assert AlertParams.objects.get().version == "1.0"
    client.put(f"{base(patient)}/thresholds/", {"diastolica_max": 95}, format="json")
    assert AlertParams.objects.filter(paciente=patient).first().version == "1.1"


# --- Generación de alertas --------------------------------------------------------------------


def test_la_alerta_guarda_la_regla_y_la_version(client_for, doctor, patient, consent):
    post_vital(client_for(patient.usuario), patient, presion_sistolica=150, presion_diastolica=80)
    alert = Alert.objects.get()
    assert alert.regla == "presion_fuera_rango" and alert.version_regla == "base"

    client_for(doctor.usuario).put(
        f"{base(patient)}/alert-params/", {"presion_alta_max": 160}, format="json"
    )
    post_vital(client_for(patient.usuario), patient, presion_sistolica=150, presion_diastolica=80)
    assert Alert.objects.count() == 1  # 150 ya está dentro del nuevo rango
    post_vital(client_for(patient.usuario), patient, presion_sistolica=170, presion_diastolica=80)
    latest = Alert.objects.first()
    assert latest.version_regla == "1.0"
    body = client_for(doctor.usuario).get(f"/api/clinical/alerts/{latest.pk}/").json()
    assert body["regla_display"] == "Valor fuera de rango · regla v1.0"


def test_alertas_repetidas_se_agrupan_maximo_tres_al_dia(client_for, patient, consent):
    client = client_for(patient.usuario)
    for minutes in (50, 40, 30, 20, 10):
        post_vital(client, patient, minutes, presion_sistolica=150, presion_diastolica=80)
    alerts = Alert.objects.filter(regla="presion_fuera_rango")
    assert alerts.count() == 3
    assert alerts.order_by("-creada_en").first().repeticiones == 3


def test_las_urgentes_nunca_se_agrupan(client_for, patient, consent):
    client = client_for(patient.usuario)
    for minutes in (40, 30, 20, 10):
        post_vital(client, patient, minutes, temperatura_c="38.4")
    assert Alert.objects.filter(regla="temperatura_alta", severidad="urgent").count() == 4


def test_ganancia_de_peso_en_48_horas(client_for, doctor, patient, consent):
    client = client_for(patient.usuario)
    post_vital(client, patient, 60 * 30, peso_kg="60.0")
    post_vital(client, patient, 10, peso_kg="61.2")
    assert not Alert.objects.filter(regla="ganancia_peso").exists()  # 1,2 kg ≤ 1,5 kg
    post_vital(client, patient, 5, peso_kg="61.8")
    alert = Alert.objects.get(regla="ganancia_peso")
    assert alert.mensaje == "Ganancia de peso de 1,8 kg en 48 h."


def test_alertas_desactivadas_no_se_generan(client_for, doctor, patient, consent):
    client_for(doctor.usuario).put(
        f"{base(patient)}/alert-params/", {"alertas_activas": {"rango": False}}, format="json"
    )
    client = client_for(patient.usuario)
    post_vital(client, patient, presion_sistolica=175, presion_diastolica=100)
    assert not Alert.objects.exists()
    # El aspecto del efluente no se puede apagar.
    client.post(
        f"{base(patient)}/exchanges/",
        {
            "fecha_hora": timezone.now().isoformat(),
            "concentracion": "1.5",
            "volumen_infundido_ml": 2000,
            "volumen_drenado_ml": 2100,
            "aspecto_efluente": "turbio",
        },
        format="json",
    )
    assert Alert.objects.get().regla == "efluente_turbio"


def test_los_textos_no_interpretan(client_for, patient, consent):
    post_vital(client_for(patient.usuario), patient, temperatura_c="38.1")
    mensaje = Alert.objects.get().mensaje
    assert mensaje == "Temperatura de 38,1 °C, por encima de 37,5 °C."
    assert "infección" not in mensaje


# --- Flujo del equipo -------------------------------------------------------------------------


def test_revisar_atender_y_reabrir(client_for, doctor, patient, consent):
    post_vital(client_for(patient.usuario), patient, temperatura_c="38.4")
    alert = Alert.objects.get()
    client = client_for(doctor.usuario)
    url = f"/api/clinical/alerts/{alert.pk}/"

    reviewed = client.patch(url, {"estado": "revisada"}, format="json").json()
    assert reviewed["estado"] == "revisada" and reviewed["revisada_por_nombre"] == "Dra. Prueba"

    attended = client.patch(
        url, {"estado": "atendida", "accion": "Llamé al paciente."}, format="json"
    ).json()
    assert attended["estado"] == "atendida" and attended["accion_tomada"] == "Llamé al paciente."
    assert client.get("/api/clinical/alerts/").json()["count"] == 0

    reopened = client.patch(url, {"estado": "nueva"}, format="json").json()
    assert reopened["estado"] == "nueva" and reopened["atendida_en"] is None
    assert reopened["accion_tomada"] == "Llamé al paciente."  # la acción se conserva

    assert client.get("/api/clinical/alerts/?estado=nueva").json()["count"] == 1
    assert client.patch(url, {"estado": "otra"}, format="json").status_code == 400


def test_orden_por_severidad(client_for, doctor, patient, consent):
    client = client_for(patient.usuario)
    post_vital(client, patient, 20, glucosa_mg_dl=300)
    post_vital(client, patient, 10, temperatura_c="38.4")
    results = (
        client_for(doctor.usuario).get("/api/clinical/alerts/?orden=severidad").json()["results"]
    )
    assert [a["severidad"] for a in results] == ["urgent", "attention"]


# --- Migración de datos -----------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_migracion_pasa_los_rangos_a_parametros_v1_0():
    executor = MigrationExecutor(connection)
    before = [("clinical", "0002_alert_params_y_flujo_alertas")]
    after = [("clinical", "0003_datos_alert_params_y_estado_alertas")]
    try:
        executor.migrate(before)
        old = executor.loader.project_state(before).apps
        role = old.get_model("accounts", "Role").objects.get(codigo="paciente")
        user = old.get_model("accounts", "User").objects.create(
            correo="migracion@test.local", nombre="Migración", rol=role, password="x"
        )
        patient = old.get_model("accounts", "Patient").objects.create(usuario=user)
        old.get_model("clinical", "ClinicalThresholds").objects.create(
            paciente=patient,
            sistolica_max=150,
            temperatura_max_c=Decimal("38.0"),
            actualizado_por=user,
        )
        OldAlert = old.get_model("clinical", "Alert")
        OldAlert.objects.create(
            paciente=patient,
            severidad="urgent",
            categoria="sintoma",
            mensaje="a",
            atendida_en=timezone.now(),
        )
        OldAlert.objects.create(
            paciente=patient, severidad="info", categoria="sintoma", mensaje="b"
        )

        executor = MigrationExecutor(connection)
        executor.migrate(after)
        new = executor.loader.project_state(after).apps
        params = new.get_model("clinical", "AlertParams").objects.get(paciente_id=patient.pk)
        assert (params.version_mayor, params.version_menor) == (1, 0)
        assert params.presion_alta_max == 150 and params.temperatura_max_c == Decimal("38.0")
        assert params.peso_max_kg is None
        states = dict(new.get_model("clinical", "Alert").objects.values_list("mensaje", "estado"))
        assert states == {"a": "atendida", "b": "nueva"}
    finally:
        MigrationExecutor(connection).migrate(
            MigrationExecutor(connection).loader.graph.leaf_nodes()
        )
