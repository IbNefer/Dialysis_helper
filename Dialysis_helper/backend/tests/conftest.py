import pytest
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Consent, Doctor, Patient, PatientCaregiver, User

PASSWORD = "Clave-de-prueba-2026"


@pytest.fixture(autouse=True)
def _fast_password_hasher(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


def make_user(correo, rol, nombre=None, **extra):
    return User.objects.create_user(
        correo=correo, password=PASSWORD, nombre=nombre or correo.split("@")[0], rol=rol, **extra
    )


@pytest.fixture
def admin_user(db):
    return make_user("admin@test.local", "administrador", is_staff=True)


@pytest.fixture
def doctor(db):
    user = make_user("doctora@test.local", "doctor", "Dra. Prueba")
    return Doctor.objects.create(usuario=user, especialidad="Nefrología", centro="Centro Test")


@pytest.fixture
def other_doctor(db):
    user = make_user("otro@test.local", "doctor", "Dr. Otro")
    return Doctor.objects.create(usuario=user, especialidad="Nefrología", centro="Otro centro")


@pytest.fixture
def patient(doctor):
    user = make_user("paciente@test.local", "paciente", "María Prueba")
    return Patient.objects.create(usuario=user, doctor=doctor)


@pytest.fixture
def other_patient(other_doctor):
    user = make_user("ajeno@test.local", "paciente", "Paciente Ajeno")
    return Patient.objects.create(usuario=user, doctor=other_doctor)


@pytest.fixture
def caregiver(patient):
    user = make_user("cuidador@test.local", "cuidador", "Pedro Cuidador")
    PatientCaregiver.objects.create(
        paciente=patient, cuidador=user, relacion="Hijo", fecha_inicio=timezone.localdate()
    )
    return user


@pytest.fixture
def consent(patient):
    return Consent.objects.create(
        paciente=patient,
        aceptado_por=patient.usuario,
        version_texto=settings.CONSENT_VERSION,
        aceptado_en=timezone.now(),
    )


@pytest.fixture
def client_for():
    def _client(user=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user)
        return client

    return _client
