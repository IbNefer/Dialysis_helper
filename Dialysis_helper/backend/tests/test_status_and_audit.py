"""Estado del paciente, cumplimiento, indicadores del panel y auditoría."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.clinical import services
from apps.clinical.models import Alert, DialysisExchange, Prescription, VitalSign

pytestmark = pytest.mark.django_db


def day_moment(days_ago: int, minutes: int = 1):
    """Un momento dentro del día local de hace `days_ago` días (ya pasado)."""
    start, _ = services.day_bounds(timezone.localdate() - timedelta(days=days_ago))
    return min(start + timedelta(minutes=minutes), timezone.now() - timedelta(seconds=1))


def plan(patient, doctor, modalidad="DPCA", per_day=4):
    return Prescription.objects.create(
        paciente=patient,
        modalidad=modalidad,
        intercambios_por_dia=per_day,
        horarios=["08:00"],
        actualizada_por=doctor.usuario,
    )


def records(patient, days: int, exchanges_per_day: int, vitals=True):
    for d in range(days):
        for i in range(exchanges_per_day):
            DialysisExchange.objects.create(
                paciente=patient,
                registrado_por=patient.usuario,
                fecha_hora=day_moment(d, 1 + i),
                concentracion="1.5",
                volumen_infundido_ml=2000,
                volumen_drenado_ml=2100,
            )
        if vitals:
            VitalSign.objects.create(
                paciente=patient,
                registrado_por=patient.usuario,
                fecha_hora=day_moment(d, 30),
                peso_kg=70,
            )


def listed(client, query=""):
    return {p["id"]: p for p in client.get(f"/api/clinical/patients/?{query}").json()["results"]}


# --- Cumplimiento y estado --------------------------------------------------------------------


def test_cumplimiento_completo_es_estable(client_for, doctor, patient):
    plan(patient, doctor)
    records(patient, 7, 4)
    row = listed(client_for(doctor.usuario))[str(patient.pk)]
    assert row["cumplimiento_pct"] == 100 and row["estado"] == "estable"
    assert row["modalidad"] == "DPCA" and row["ultimo_registro"] is not None


def test_cumplimiento_bajo_pone_en_atencion(client_for, doctor, patient):
    plan(patient, doctor)
    records(patient, 7, 2, vitals=False)  # 14 de 35 esperados = 40 %
    row = listed(client_for(doctor.usuario))[str(patient.pk)]
    assert row["cumplimiento_pct"] == 40 and row["estado"] == "atencion"


def test_dpa_espera_una_sesion_por_noche(client_for, doctor, patient):
    plan(patient, doctor, modalidad="DPA", per_day=5)
    records(patient, 7, 1)
    assert listed(client_for(doctor.usuario))[str(patient.pk)]["cumplimiento_pct"] == 100


def test_estado_por_alertas_abiertas(client_for, doctor, patient):
    plan(patient, doctor)
    records(patient, 7, 4)
    client = client_for(doctor.usuario)
    alert = Alert.objects.create(
        paciente=patient, severidad="attention", categoria="signos_vitales", mensaje="x"
    )
    assert listed(client)[str(patient.pk)]["estado"] == "atencion"
    Alert.objects.create(paciente=patient, severidad="urgent", categoria="sintoma", mensaje="y")
    assert listed(client)[str(patient.pk)]["estado"] == "urgente"
    # Revisada sigue abierta; solo "atendida" la cierra.
    Alert.objects.filter(severidad="urgent").update(estado="revisada")
    assert listed(client)[str(patient.pk)]["estado"] == "urgente"
    Alert.objects.update(estado="atendida")
    assert listed(client)[str(patient.pk)]["estado"] == "estable"
    assert alert.pk


def test_filtros_por_estado_y_sin_registros(client_for, doctor, patient, other_doctor):
    from apps.accounts.models import Patient

    from .conftest import make_user

    plan(patient, doctor)
    records(patient, 7, 4)
    quiet = Patient.objects.create(
        usuario=make_user("quieto@test.local", "paciente"), doctor=doctor
    )
    client = client_for(doctor.usuario)
    assert set(listed(client, "estado=estable")) == {str(patient.pk)}
    assert set(listed(client, "estado=atencion")) == {str(quiet.pk)}
    assert set(listed(client, "sin_registros=true")) == {str(quiet.pk)}
    assert listed(client)[str(quiet.pk)]["ultimo_registro"] is None


# --- Panel ------------------------------------------------------------------------------------


def test_indicadores_del_panel_por_periodo(client_for, doctor, patient):
    plan(patient, doctor)
    records(patient, 3, 4)
    Alert.objects.create(paciente=patient, severidad="urgent", categoria="sintoma", mensaje="y")
    client = client_for(doctor.usuario)

    today = client.get("/api/clinical/summary/").json()
    assert today["periodo_dias"] == 1 and today["cumplimiento_promedio_pct"] == 100
    assert today["estado_pacientes"] == {"estable": 0, "atencion": 0, "urgente": 1}
    assert today["alertas_urgentes_abiertas"] == 1 and today["alertas_por_atender"]["total"] == 1

    week = client.get("/api/clinical/summary/?periodo=7").json()
    assert week["periodo_dias"] == 7
    assert week["cumplimiento_promedio_pct"] == round(15 * 100 / 35)  # 3 de 7 días

    days = client.get("/api/clinical/summary/records-by-day/?dias=9").json()
    assert len(days) == 9 and days[-1]["registros"] == 5 and days[0]["registros"] == 0
    assert client_for(patient.usuario).get("/api/clinical/summary/").status_code == 403


# --- Auditoría --------------------------------------------------------------------------------


def test_cada_lectura_y_cambio_de_ficha_queda_auditado(
    client_for, doctor, patient, other_doctor, admin_user
):
    client = client_for(doctor.usuario)
    client.get("/api/clinical/patients/")  # la lista no es una ficha
    assert not AuditLog.objects.exists()

    client.get(f"/api/clinical/patients/{patient.pk}/", REMOTE_ADDR="10.0.0.7")
    client.put(f"/api/clinical/patients/{patient.pk}/alert-params/", {"presion_alta_max": 150})
    log = list(AuditLog.objects.order_by("creado_en").values_list("accion", "paciente_id", "ip"))
    assert log == [("lectura", patient.pk, "10.0.0.7"), ("cambio", patient.pk, "127.0.0.1")]

    # Un intento de ver la ficha de otro doctor (404) no se registra como acceso.
    client_for(other_doctor.usuario).get(f"/api/clinical/patients/{patient.pk}/")
    assert AuditLog.objects.count() == 2

    alert = Alert.objects.create(
        paciente=patient, severidad="info", categoria="sintoma", mensaje="z"
    )
    client.patch(f"/api/clinical/alerts/{alert.pk}/", {"estado": "revisada"}, format="json")
    assert AuditLog.objects.filter(accion="cambio", ruta__contains="/alerts/").count() == 1

    assert client.get("/api/audit/logs/").status_code == 403
    admin_view = client_for(admin_user).get(f"/api/audit/logs/?paciente={patient.pk}").json()
    assert admin_view["count"] == 3 and admin_view["results"][0]["usuario_nombre"] == "Dra. Prueba"
