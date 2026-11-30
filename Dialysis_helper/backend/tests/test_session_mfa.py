"""Inicio de sesión del equipo de salud: segundo factor, cookie del refresh y CSRF."""

import re
from datetime import timedelta

import pyotp
import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.accounts.models import OtpChallenge

from .conftest import PASSWORD

pytestmark = pytest.mark.django_db

LOGIN = "/api/accounts/token/"
VERIFY = "/api/accounts/token/verify/"
REFRESH = "/api/accounts/token/refresh/"
LOGOUT = "/api/accounts/logout/"
SETUP = "/api/accounts/mfa/setup/"


def enroll(user) -> pyotp.TOTP:
    user.mfa_secreto = pyotp.random_base32()
    user.mfa_activo = True
    user.save(update_fields=["mfa_secreto", "mfa_activo"])
    return pyotp.TOTP(user.mfa_secreto)


def start(client, user):
    response = client.post(LOGIN, {"correo": user.correo, "password": PASSWORD}, format="json")
    assert response.status_code == 200, response.json()
    return response.json()


def web_login(client, user, totp):
    challenge = start(client, user)
    response = client.post(
        VERIFY, {"desafio": challenge["desafio"], "codigo": totp.now()}, format="json"
    )
    assert response.status_code == 200, response.json()
    return response


# --- Segundo factor ---------------------------------------------------------------------------


def test_doctor_recibe_un_reto_y_no_tokens(doctor):
    body = start(APIClient(), doctor.usuario)
    assert body["mfa_requerido"] is True and body["desafio"]
    assert "access" not in body and "refresh" not in body


def test_paciente_sigue_entrando_sin_segundo_factor(patient):
    body = start(APIClient(), patient.usuario)
    assert body["access"] and body["refresh"]
    assert "mfa_requerido" not in body


def test_alta_del_segundo_factor_con_qr(doctor):
    client = APIClient()
    challenge = start(client, doctor.usuario)
    assert challenge["mfa_configurado"] is False

    setup = client.post(SETUP, {"desafio": challenge["desafio"]}, format="json").json()
    assert setup["qr_svg"].lstrip().startswith("<svg") and "otpauth://" in setup["uri"]

    response = client.post(
        VERIFY,
        {"desafio": challenge["desafio"], "codigo": pyotp.TOTP(setup["secreto"]).now()},
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["access"] and "refresh" not in response.json()
    doctor.usuario.refresh_from_db()
    assert doctor.usuario.mfa_activo is True and doctor.usuario.mfa_secreto == setup["secreto"]


def test_setup_no_se_repite_si_ya_esta_configurado(doctor):
    enroll(doctor.usuario)
    client = APIClient()
    challenge = start(client, doctor.usuario)
    response = client.post(SETUP, {"desafio": challenge["desafio"]}, format="json")
    assert response.status_code == 409 and response.json()["code"] == "mfa_already_configured"


def test_codigo_incorrecto_y_limite_de_intentos(doctor, settings):
    settings.MFA_MAX_ATTEMPTS = 3
    enroll(doctor.usuario)
    client = APIClient()
    challenge = start(client, doctor.usuario)
    for _ in range(3):
        wrong = client.post(VERIFY, {"desafio": challenge["desafio"], "codigo": "000000"})
        assert wrong.status_code == 400 and wrong.json()["code"] == "mfa_code_invalid"
    blocked = client.post(VERIFY, {"desafio": challenge["desafio"], "codigo": "000000"})
    assert blocked.status_code == 401 and blocked.json()["code"] == "mfa_too_many_attempts"


def test_un_codigo_no_se_puede_reutilizar(doctor):
    totp = enroll(doctor.usuario)
    code = totp.now()
    client = APIClient()
    first = start(client, doctor.usuario)
    assert client.post(VERIFY, {"desafio": first["desafio"], "codigo": code}).status_code == 200
    second = start(client, doctor.usuario)
    again = client.post(VERIFY, {"desafio": second["desafio"], "codigo": code})
    assert again.status_code == 400


def test_reto_vencido_o_usado_no_sirve(doctor):
    totp = enroll(doctor.usuario)
    client = APIClient()
    challenge = start(client, doctor.usuario)
    OtpChallenge.objects.update(expira_en=timezone.now() - timedelta(seconds=1))
    response = client.post(VERIFY, {"desafio": challenge["desafio"], "codigo": totp.now()})
    assert response.status_code == 401 and response.json()["code"] == "mfa_challenge_invalid"


def test_codigo_demo_solo_funciona_con_debug(doctor, settings):
    enroll(doctor.usuario)
    settings.MFA_DEMO_CODE = "123456"

    settings.DEBUG = True
    client = APIClient()
    challenge = start(client, doctor.usuario)
    ok = client.post(VERIFY, {"desafio": challenge["desafio"], "codigo": "123456"})
    assert ok.status_code == 200

    # En producción (DEBUG=False) el código de demostración nunca se acepta.
    settings.DEBUG = False
    challenge = start(client, doctor.usuario)
    denied = client.post(VERIFY, {"desafio": challenge["desafio"], "codigo": "123456"})
    assert denied.status_code == 400 and denied.json()["code"] == "mfa_code_invalid"


def test_codigo_demo_no_sirve_para_el_alta(doctor, settings):
    settings.DEBUG = True
    settings.MFA_DEMO_CODE = "123456"
    client = APIClient()
    challenge = start(client, doctor.usuario)
    client.post(SETUP, {"desafio": challenge["desafio"]})
    response = client.post(VERIFY, {"desafio": challenge["desafio"], "codigo": "123456"})
    assert response.status_code == 400


def test_verify_tiene_limite_de_intentos_por_ip(doctor, monkeypatch):
    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        {**ScopedRateThrottle.THROTTLE_RATES, "mfa": "2/min"},
    )
    client = APIClient()
    statuses = [
        client.post(VERIFY, {"desafio": "x", "codigo": "123456"}).status_code for _ in range(3)
    ]
    assert statuses[-1] == 429


# --- Cookie del refresh y CSRF ----------------------------------------------------------------


def test_verify_entrega_refresh_en_cookie_httponly(doctor):
    totp = enroll(doctor.usuario)
    client = APIClient()
    web_login(client, doctor.usuario, totp)
    cookie = client.cookies["dph_refresh"]
    assert cookie.value and cookie["httponly"] and cookie["path"] == "/api/accounts/"
    assert cookie["samesite"] == "Lax"
    assert client.cookies["csrftoken"].value


def test_refresh_con_cookie_exige_csrf_y_rota(doctor):
    totp = enroll(doctor.usuario)
    client = APIClient(enforce_csrf_checks=True)
    web_login(client, doctor.usuario, totp)
    old = client.cookies["dph_refresh"].value

    assert client.post(REFRESH).status_code == 403

    csrf = client.cookies["csrftoken"].value
    response = client.post(REFRESH, HTTP_X_CSRFTOKEN=csrf)
    assert response.status_code == 200 and response.json()["access"]
    assert "refresh" not in response.json()
    assert client.cookies["dph_refresh"].value != old


def test_logout_con_cookie_invalida_la_sesion(doctor):
    totp = enroll(doctor.usuario)
    client = APIClient(enforce_csrf_checks=True)
    web_login(client, doctor.usuario, totp)
    old = client.cookies["dph_refresh"].value
    csrf = client.cookies["csrftoken"].value

    assert client.post(LOGOUT, HTTP_X_CSRFTOKEN=csrf).status_code == 205
    assert client.cookies["dph_refresh"].value == ""

    client.cookies["dph_refresh"] = old
    again = client.post(REFRESH, HTTP_X_CSRFTOKEN=csrf)
    assert again.status_code == 401 and again.json()["code"] == "session_expired"


def test_refresh_sin_sesion(doctor):
    response = APIClient().post(REFRESH)
    assert response.status_code == 401 and response.json()["code"] == "session_missing"


def test_app_movil_sigue_usando_el_cuerpo(patient):
    client = APIClient()
    tokens = start(client, patient.usuario)
    refreshed = client.post(REFRESH, {"refresh": tokens["refresh"]}, format="json")
    assert refreshed.status_code == 200 and refreshed.json()["refresh"]
    bad = client.post(REFRESH, {"refresh": "no-es-un-token"}, format="json")
    assert bad.status_code == 401
    logout = client.post(LOGOUT, {"refresh": refreshed.json()["refresh"]}, format="json")
    assert logout.status_code == 205


def test_cookie_de_paciente_no_abre_el_panel(patient):
    """Aunque alguien ponga un refresh de paciente en la cookie, el panel no lo acepta."""
    tokens = start(APIClient(), patient.usuario)
    client = APIClient()
    client.cookies["dph_refresh"] = tokens["refresh"]
    assert client.post(REFRESH).status_code == 401


# --- Administración del segundo factor --------------------------------------------------------


def test_admin_restablece_el_segundo_factor(client_for, admin_user, doctor):
    totp = enroll(doctor.usuario)
    web_login(APIClient(), doctor.usuario, totp)
    assert OutstandingToken.objects.filter(user=doctor.usuario).exists()

    assert (
        client_for(doctor.usuario)
        .post(f"/api/accounts/users/{doctor.usuario.pk}/reset-mfa/")
        .status_code
        == 403
    )
    response = client_for(admin_user).post(f"/api/accounts/users/{doctor.usuario.pk}/reset-mfa/")
    assert response.status_code == 204

    doctor.usuario.refresh_from_db()
    assert doctor.usuario.mfa_activo is False and doctor.usuario.mfa_secreto == ""
    assert (
        not OutstandingToken.objects.filter(user=doctor.usuario)
        .exclude(pk__in=BlacklistedToken.objects.values("token_id"))
        .exists()
    )
    assert start(APIClient(), doctor.usuario)["mfa_configurado"] is False


# --- Invitaciones -----------------------------------------------------------------------------

CODE = re.compile(r"^DPH-[ABCDEFGHJKMNPQRSTUVWXYZ2-9]{4}-[ABCDEFGHJKMNPQRSTUVWXYZ2-9]{4}$")


def test_codigo_de_invitacion_dph_que_vence_en_72_horas(client_for, doctor):
    created = client_for(doctor.usuario).post(
        "/api/accounts/invitations/",
        {"correo": "nuevo@test.local", "nombre": "Nuevo", "rol_destino": "paciente"},
        format="json",
    )
    body = created.json()
    assert CODE.match(body["codigo"]), body["codigo"]
    expires = timezone.datetime.fromisoformat(body["expira_en"])
    assert abs(expires - (timezone.now() + timedelta(hours=72))) < timedelta(minutes=1)

    # Se acepta escrito sin prefijo ni guiones y en minúsculas.
    core = body["codigo"][4:].replace("-", "").lower()
    preview = APIClient().post("/api/accounts/invitations/validate/", {"codigo": core})
    assert preview.status_code == 200


def test_doctor_invitado_configura_segundo_factor_al_activar(client_for, admin_user):
    code = (
        client_for(admin_user)
        .post(
            "/api/accounts/invitations/",
            {"correo": "nueva.doctora@test.local", "nombre": "Dra. Nueva", "rol_destino": "doctor"},
            format="json",
        )
        .json()["codigo"]
    )
    activated = APIClient().post(
        "/api/accounts/invitations/activate/",
        {"codigo": code, "nombre": "Dra. Nueva", "password": "Clave-segura-2026"},
    )
    assert activated.status_code == 201
    assert activated.json()["mfa_requerido"] is True and "access" not in activated.json()
