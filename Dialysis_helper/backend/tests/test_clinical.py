from datetime import timedelta

import pytest
from django.utils import timezone

from apps.clinical.models import Alert, DialysisExchange

pytestmark = pytest.mark.django_db


def base(patient):
    return f"/api/clinical/patients/{patient.pk}"


def exchange_payload(**extra):
    payload = {
        "fecha_hora": timezone.now().isoformat(),
        "concentracion": "1.5",
        "volumen_infundido_ml": 2000,
        "volumen_drenado_ml": 2200,
        "aspecto_efluente": "claro",
    }
    payload.update(extra)
    return payload


# --- Alcance por rol -------------------------------------------------------------------------


def test_doctor_ve_solo_sus_pacientes(client_for, doctor, patient, other_patient):
    response = client_for(doctor.usuario).get("/api/clinical/patients/")
    ids = [p["id"] for p in response.json()["results"]]
    assert ids == [str(patient.pk)]
    assert client_for(doctor.usuario).get(f"{base(other_patient)}/").status_code == 404


def test_paciente_y_cuidador_ven_solo_al_paciente(client_for, patient, caregiver, other_patient):
    for user in (patient.usuario, caregiver):
        response = client_for(user).get("/api/clinical/patients/")
        assert [p["id"] for p in response.json()["results"]] == [str(patient.pk)]
        assert client_for(user).get(f"{base(other_patient)}/vitals/").status_code == 404


def test_admin_ve_todos(client_for, admin_user, patient, other_patient):
    assert client_for(admin_user).get("/api/clinical/patients/").json()["count"] == 2


# --- Registros -------------------------------------------------------------------------------


def test_registro_requiere_consentimiento(client_for, patient):
    response = client_for(patient.usuario).post(
        f"{base(patient)}/exchanges/", exchange_payload(), format="json"
    )
    assert response.status_code == 403
    assert response.json()["code"] == "consent_required"


def test_paciente_registra_intercambio_y_calcula_balance(client_for, patient, consent):
    response = client_for(patient.usuario).post(
        f"{base(patient)}/exchanges/", exchange_payload(), format="json"
    )
    assert response.status_code == 201
    assert response.json()["balance_ml"] == 200
    assert not Alert.objects.exists()


def test_efluente_turbio_genera_alerta_urgente(client_for, patient, consent):
    client_for(patient.usuario).post(
        f"{base(patient)}/exchanges/",
        exchange_payload(aspecto_efluente="turbio"),
        format="json",
    )
    alert = Alert.objects.get()
    assert alert.severidad == "urgent" and alert.categoria == "intercambio"


def test_balance_negativo_genera_alerta(client_for, patient, consent):
    client_for(patient.usuario).post(
        f"{base(patient)}/exchanges/",
        exchange_payload(volumen_drenado_ml=1500),
        format="json",
    )
    assert Alert.objects.get().severidad == "attention"


def test_signos_fuera_de_rango_y_rangos_personalizados(client_for, doctor, patient, consent):
    patient_client = client_for(patient.usuario)
    vital = {
        "fecha_hora": timezone.now().isoformat(),
        "presion_sistolica": 150,
        "presion_diastolica": 85,
    }
    patient_client.post(f"{base(patient)}/vitals/", vital, format="json")
    assert Alert.objects.count() == 1

    # El doctor sube el máximo de sistólica para este paciente: ya no alerta.
    response = client_for(doctor.usuario).put(
        f"{base(patient)}/thresholds/", {"sistolica_max": 160}, format="json"
    )
    assert response.status_code == 200
    assert response.json()["efectivos"]["sistolica_max"] == 160
    patient_client.post(f"{base(patient)}/vitals/", vital, format="json")
    assert Alert.objects.count() == 1


def test_validaciones_de_signos_vitales(client_for, patient, consent):
    client = client_for(patient.usuario)
    url = f"{base(patient)}/vitals/"
    now = timezone.now().isoformat()
    assert client.post(url, {"fecha_hora": now}, format="json").status_code == 400
    only_sys = {"fecha_hora": now, "presion_sistolica": 120}
    assert client.post(url, only_sys, format="json").status_code == 400
    inverted = {"fecha_hora": now, "presion_sistolica": 70, "presion_diastolica": 90}
    assert client.post(url, inverted, format="json").status_code == 400
    future = (timezone.now() + timedelta(days=1)).isoformat()
    assert client.post(url, {"fecha_hora": future, "peso_kg": 70}, format="json").status_code == 400


def test_sintoma_intenso_es_urgente(client_for, caregiver, patient, consent):
    response = client_for(caregiver).post(
        f"{base(patient)}/symptoms/",
        {"fecha_hora": timezone.now().isoformat(), "tipo": "fiebre", "intensidad": 8},
        format="json",
    )
    assert response.status_code == 201
    assert Alert.objects.get().severidad == "urgent"


def test_liquidos_no_alertan_si_el_doctor_no_los_activo(client_for, patient, consent):
    client = client_for(patient.usuario)
    for _ in range(3):
        client.post(
            f"{base(patient)}/fluids/",
            {"fecha_hora": timezone.now().isoformat(), "cantidad_ml": 600},
            format="json",
        )
    assert not Alert.objects.filter(categoria="liquidos").exists()


def test_liquidos_sobre_el_limite_alertan_una_vez(client_for, doctor, patient, consent):
    client_for(doctor.usuario).put(
        f"{base(patient)}/alert-params/",
        {"liquidos_activo": True, "limite_liquidos_ml": 1000},
        format="json",
    )
    client = client_for(patient.usuario)
    for _ in range(3):
        client.post(
            f"{base(patient)}/fluids/",
            {"fecha_hora": timezone.now().isoformat(), "cantidad_ml": 600},
            format="json",
        )
    assert Alert.objects.filter(categoria="liquidos").count() == 1


def test_doctor_no_registra_datos(client_for, doctor, patient, consent):
    response = client_for(doctor.usuario).post(
        f"{base(patient)}/exchanges/", exchange_payload(), format="json"
    )
    assert response.status_code == 403


def test_solo_el_autor_corrige_y_dentro_de_la_ventana(client_for, patient, caregiver, consent):
    created = client_for(patient.usuario).post(
        f"{base(patient)}/exchanges/", exchange_payload(), format="json"
    )
    url = f"{base(patient)}/exchanges/{created.json()['id']}/"

    assert client_for(caregiver).patch(url, {"notas": "x"}, format="json").status_code == 403
    assert client_for(patient.usuario).patch(url, {"notas": "ok"}, format="json").status_code == 200

    DialysisExchange.objects.update(creado_en=timezone.now() - timedelta(days=2))
    assert client_for(patient.usuario).delete(url).status_code == 403


def test_filtro_por_fechas(client_for, patient, consent):
    client = client_for(patient.usuario)
    old = (timezone.now() - timedelta(days=5)).isoformat()
    client.post(f"{base(patient)}/exchanges/", exchange_payload(fecha_hora=old), format="json")
    client.post(f"{base(patient)}/exchanges/", exchange_payload(), format="json")
    today = timezone.localdate().isoformat()
    response = client.get(f"{base(patient)}/exchanges/?desde={today}")
    assert response.json()["count"] == 1
    same_day = client.get(f"/api/clinical/exchanges/?desde={today}&hasta={today}")
    assert same_day.json()["count"] == 1


# --- Prescripción, resumen y alertas ---------------------------------------------------------


def test_prescripcion_y_dashboard(client_for, doctor, patient, consent):
    doctor_client = client_for(doctor.usuario)
    assert doctor_client.get(f"{base(patient)}/prescription/").status_code == 204

    bad = doctor_client.put(
        f"{base(patient)}/prescription/",
        {"intercambios_por_dia": 4, "horarios": ["08:00", "12:00"]},
        format="json",
    )
    assert bad.status_code == 400

    ok = doctor_client.put(
        f"{base(patient)}/prescription/",
        {
            "intercambios_por_dia": 2,
            "horarios": ["20:00", "08:00"],
            "limite_liquidos_ml": 800,
        },
        format="json",
    )
    assert ok.status_code == 200
    assert ok.json()["horarios"] == ["08:00", "20:00"]

    client_for(patient.usuario).post(
        f"{base(patient)}/exchanges/", exchange_payload(), format="json"
    )
    dashboard = client_for(patient.usuario).get("/api/clinical/me/dashboard/").json()
    assert dashboard["intercambios"]["realizados"] == 1
    assert dashboard["intercambios"]["total"] == 2
    assert dashboard["liquidos"]["limite_ml"] == 800
    assert dashboard["consentimiento_vigente"] is True


def test_paciente_no_edita_prescripcion(client_for, patient):
    response = client_for(patient.usuario).put(
        f"{base(patient)}/prescription/", {"intercambios_por_dia": 3}, format="json"
    )
    assert response.status_code == 403


def test_historial_por_dia(client_for, patient, consent):
    client_for(patient.usuario).post(
        f"{base(patient)}/exchanges/", exchange_payload(), format="json"
    )
    history = client_for(patient.usuario).get(f"{base(patient)}/history/?dias=7").json()
    assert len(history) == 7
    assert history[-1]["intercambios"] == 1 and history[-1]["balance_ml"] == 200


def test_doctor_atiende_alerta_y_resumen(client_for, doctor, patient, consent):
    client_for(patient.usuario).post(
        f"{base(patient)}/exchanges/",
        exchange_payload(aspecto_efluente="turbio"),
        format="json",
    )
    doctor_client = client_for(doctor.usuario)
    summary = doctor_client.get("/api/clinical/summary/").json()
    assert summary["alertas_pendientes"]["urgent"] == 1
    assert summary["intercambios_hoy"] == 1

    listed = doctor_client.get("/api/clinical/patients/").json()["results"][0]
    assert listed["alertas_urgentes"] == 1 and listed["consentimiento_vigente"] is True

    alert_id = doctor_client.get("/api/clinical/alerts/").json()["results"][0]["id"]
    attended = doctor_client.post(
        f"/api/clinical/alerts/{alert_id}/attend/", {"nota": "Llamé al paciente."}
    )
    assert attended.json()["estado"] == "atendida"
    assert doctor_client.get("/api/clinical/alerts/").json()["count"] == 0
    assert doctor_client.get("/api/clinical/summary/").json()["alertas_pendientes"]["total"] == 0


def test_paciente_marca_leida_pero_no_atiende(client_for, patient, consent):
    client = client_for(patient.usuario)
    client.post(
        f"{base(patient)}/exchanges/",
        exchange_payload(aspecto_efluente="turbio"),
        format="json",
    )
    alert_id = client.get("/api/clinical/alerts/").json()["results"][0]["id"]
    read = client.post(f"/api/clinical/alerts/{alert_id}/read/").json()
    # La lectura del paciente no cambia el flujo del equipo.
    assert read["leida_por_paciente"] is True and read["estado"] == "nueva"
    assert client.post(f"/api/clinical/alerts/{alert_id}/attend/").status_code == 403
    patch = client.patch(f"/api/clinical/alerts/{alert_id}/", {"estado": "atendida"})
    assert patch.status_code == 403


def test_feed_de_intercambios_del_doctor(client_for, doctor, patient, other_patient, consent):
    client_for(patient.usuario).post(
        f"{base(patient)}/exchanges/", exchange_payload(), format="json"
    )
    feed = client_for(doctor.usuario).get("/api/clinical/exchanges/").json()
    assert feed["count"] == 1
    assert feed["results"][0]["paciente_nombre"] == "María Prueba"


def test_resumen_solo_equipo_de_salud(client_for, patient):
    assert client_for(patient.usuario).get("/api/clinical/summary/").status_code == 403
