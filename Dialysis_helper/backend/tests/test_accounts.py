from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Invitation, Patient, PatientCaregiver, User

from .conftest import PASSWORD

pytestmark = pytest.mark.django_db


# --- Sesión y perfil -------------------------------------------------------------------------


def test_login_devuelve_tokens_y_me_responde(patient):
    client = APIClient()
    response = client.post(
        "/api/accounts/token/", {"correo": patient.usuario.correo, "password": PASSWORD}
    )
    assert response.status_code == 200
    access = response.json()["access"]

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    me = client.get("/api/accounts/me/")
    assert me.status_code == 200
    assert me.json()["rol"]["codigo"] == "paciente"
    assert me.json()["perfil_paciente"]["id"] == str(patient.pk)


def test_me_requiere_sesion():
    assert APIClient().get("/api/accounts/me/").status_code == 401


def test_roles_lista_sin_paginar(client_for, patient):
    response = client_for(patient.usuario).get("/api/accounts/roles/")
    assert response.status_code == 200
    assert {r["codigo"] for r in response.json()} >= {"doctor", "paciente", "cuidador"}


def test_cambiar_contrasena(client_for, patient):
    client = client_for(patient.usuario)
    bad = client.post(
        "/api/accounts/me/password/",
        {"password_actual": "otra", "password_nueva": "Nueva-clave-2026"},
    )
    assert bad.status_code == 400
    ok = client.post(
        "/api/accounts/me/password/",
        {"password_actual": PASSWORD, "password_nueva": "Nueva-clave-2026"},
    )
    assert ok.status_code == 204
    patient.usuario.refresh_from_db()
    assert patient.usuario.check_password("Nueva-clave-2026")


# --- Invitaciones ----------------------------------------------------------------------------


def _invite(client, **data):
    payload = {"correo": "nuevo@test.local", "nombre": "Nuevo Paciente", "rol_destino": "paciente"}
    payload.update(data)
    return client.post("/api/accounts/invitations/", payload, format="json")


def test_flujo_completo_de_invitacion_de_paciente(client_for, doctor):
    created = _invite(client_for(doctor.usuario))
    assert created.status_code == 201
    code = created.json()["codigo"]
    assert len(mail.outbox) == 1 and code in mail.outbox[0].body

    # En la base solo se guarda el hash del código.
    assert not Invitation.objects.filter(codigo_hash=code).exists()

    public = APIClient()
    preview = public.post("/api/accounts/invitations/validate/", {"codigo": code.lower()})
    assert preview.status_code == 200
    assert preview.json()["invitado_por"] == "Dra. Prueba"

    activated = public.post(
        "/api/accounts/invitations/activate/",
        {"codigo": code, "nombre": "Nuevo Paciente", "password": "Clave-segura-2026"},
    )
    assert activated.status_code == 201
    body = activated.json()
    assert body["access"] and body["refresh"]
    assert body["user"]["rol"]["codigo"] == "paciente"
    assert Patient.objects.get(usuario__correo="nuevo@test.local").doctor == doctor

    again = public.post("/api/accounts/invitations/validate/", {"codigo": code})
    assert again.status_code == 409
    assert again.json()["code"] == "invitation_used"


def test_codigo_invalido_y_vencido(client_for, doctor):
    public = APIClient()
    invalid = public.post("/api/accounts/invitations/validate/", {"codigo": "ZZZZ-ZZZZ"})
    assert invalid.status_code == 404
    assert invalid.json()["code"] == "invitation_invalid"

    code = _invite(client_for(doctor.usuario)).json()["codigo"]
    Invitation.objects.update(expira_en=timezone.now() - timedelta(minutes=1))
    expired = public.post("/api/accounts/invitations/validate/", {"codigo": code})
    assert expired.status_code == 410
    assert expired.json()["code"] == "invitation_expired"


def test_invitacion_revocada_no_sirve(client_for, doctor):
    client = client_for(doctor.usuario)
    created = _invite(client).json()
    assert client.post(f"/api/accounts/invitations/{created['id']}/revoke/").status_code == 200
    response = APIClient().post(
        "/api/accounts/invitations/validate/", {"codigo": created["codigo"]}
    )
    assert response.status_code == 404


def test_activacion_rechaza_contrasena_debil(client_for, doctor):
    code = _invite(client_for(doctor.usuario)).json()["codigo"]
    response = APIClient().post(
        "/api/accounts/invitations/activate/",
        {"codigo": code, "nombre": "X", "password": "123"},
    )
    assert response.status_code == 400
    assert "password" in response.json()
    assert not User.objects.filter(correo="nuevo@test.local").exists()


def test_invitacion_de_cuidador_vincula_al_paciente(client_for, doctor, patient):
    created = _invite(
        client_for(doctor.usuario),
        correo="familia@test.local",
        rol_destino="cuidador",
        paciente=str(patient.pk),
        relacion="Hija",
    )
    assert created.status_code == 201
    APIClient().post(
        "/api/accounts/invitations/activate/",
        {"codigo": created.json()["codigo"], "nombre": "Ana", "password": "Clave-segura-2026"},
    )
    link = PatientCaregiver.objects.get(cuidador__correo="familia@test.local")
    assert link.paciente == patient and link.relacion == "Hija"


def test_doctor_no_invita_cuidador_de_paciente_ajeno(client_for, doctor, other_patient):
    response = _invite(
        client_for(doctor.usuario),
        rol_destino="cuidador",
        paciente=str(other_patient.pk),
    )
    assert response.status_code == 400


def test_doctor_no_invita_doctores_ni_pacientes_invitan(client_for, doctor, patient):
    assert _invite(client_for(doctor.usuario), rol_destino="doctor").status_code == 400
    assert _invite(client_for(patient.usuario)).status_code == 403


def test_doctor_solo_ve_sus_invitaciones(client_for, doctor, other_doctor):
    _invite(client_for(other_doctor.usuario))
    response = client_for(doctor.usuario).get("/api/accounts/invitations/")
    assert response.json()["count"] == 0


# --- Consentimiento --------------------------------------------------------------------------


def test_consentimiento_aceptar_consultar_y_retirar(client_for, patient):
    client = client_for(patient.usuario)
    before = client.get("/api/accounts/consents/current/")
    assert before.json()["aceptado"] is False

    wrong = client.post("/api/accounts/consents/", {"version": "0.1"})
    assert wrong.status_code == 400

    accepted = client.post("/api/accounts/consents/", {"version": "1.0"})
    assert accepted.status_code == 201
    assert client.get("/api/accounts/consents/current/").json()["aceptado"] is True

    assert client.post("/api/accounts/consents/withdraw/").status_code == 204
    assert client.get("/api/accounts/consents/current/").json()["aceptado"] is False


def test_cuidador_acepta_por_su_paciente(client_for, patient, caregiver):
    response = client_for(caregiver).post(
        "/api/accounts/consents/", {"version": "1.0", "paciente": str(patient.pk)}
    )
    assert response.status_code == 201
    assert response.json()["aceptado_por_nombre"] == "Pedro Cuidador"


def test_historial_de_consentimiento_filtra_por_paciente(
    client_for, doctor, consent, patient, other_patient
):
    client = client_for(doctor.usuario)
    response = client.get(f"/api/accounts/consents/?paciente={patient.pk}")
    assert response.status_code == 200
    assert [c["id"] for c in response.json()["results"]] == [str(consent.pk)]

    # Un paciente ajeno no aparece aunque se pida explícitamente.
    ajeno = client.get(f"/api/accounts/consents/?paciente={other_patient.pk}")
    assert ajeno.json()["count"] == 0

    assert client.get("/api/accounts/consents/?paciente=no-es-uuid").status_code == 400


def test_doctor_no_acepta_consentimiento(client_for, doctor, patient):
    response = client_for(doctor.usuario).post(
        "/api/accounts/consents/", {"version": "1.0", "paciente": str(patient.pk)}
    )
    assert response.status_code == 403


# --- Administración --------------------------------------------------------------------------


def test_admin_lista_y_desactiva_usuarios(client_for, admin_user, patient):
    client = client_for(admin_user)
    listed = client.get("/api/accounts/users/?rol=paciente")
    assert listed.json()["count"] == 1
    response = client.patch(
        f"/api/accounts/users/{patient.usuario.pk}/", {"activo": False}, format="json"
    )
    assert response.status_code == 200
    patient.usuario.refresh_from_db()
    assert patient.usuario.activo is False


def test_lista_de_doctores_cuenta_pacientes_activos(
    client_for, admin_user, doctor, other_doctor, patient, other_patient
):
    other_patient.activo = False
    other_patient.save()
    response = client_for(admin_user).get("/api/accounts/doctors/")
    assert response.status_code == 200
    counts = {d["id"]: d["pacientes"] for d in response.json()["results"]}
    assert counts == {str(doctor.pk): 1, str(other_doctor.pk): 0}


def test_paciente_no_lista_doctores(client_for, patient):
    assert client_for(patient.usuario).get("/api/accounts/doctors/").status_code == 403


def test_usuarios_solo_admin(client_for, doctor):
    assert client_for(doctor.usuario).get("/api/accounts/users/").status_code == 403
