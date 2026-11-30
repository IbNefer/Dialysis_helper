"""Reglas de negocio del módulo de acceso: invitaciones, consentimiento y alcance por rol."""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.exceptions import CodedError

from .models import Consent, Doctor, Invitation, Patient, PatientCaregiver, User
from .permissions import ADMIN, CUIDADOR, DOCTOR, PACIENTE, role_of

# Sin 0/O ni 1/I/L para que el código se pueda dictar por teléfono sin confusiones.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


# --- Alcance por rol -------------------------------------------------------------------------


def accessible_patients(user):
    """Pacientes que el usuario puede ver según su rol."""
    qs = Patient.objects.select_related("usuario", "doctor__usuario")
    role = role_of(user)
    if role == ADMIN:
        return qs
    if role == DOCTOR:
        return qs.filter(doctor__usuario=user)
    if role == PACIENTE:
        return qs.filter(usuario=user)
    if role == CUIDADOR:
        return qs.filter(cuidadores__cuidador=user, cuidadores__activo=True).distinct()
    return qs.none()


# --- Invitaciones ----------------------------------------------------------------------------


CODE_PREFIX = "DPH"


def normalize_code(code: str) -> str:
    """Deja solo los 8 caracteres del código: acepta "DPH-ABCD-2345", "abcd2345", etc."""
    raw = "".join(ch for ch in (code or "").upper() if ch.isalnum())
    if len(raw) == 11 and raw.startswith(CODE_PREFIX):
        raw = raw[3:]
    return raw


def hash_code(code: str) -> str:
    return hashlib.sha256(normalize_code(code).encode()).hexdigest()


def generate_code() -> str:
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    return f"{CODE_PREFIX}-{raw[:4]}-{raw[4:]}"


def create_invitation(
    *, creada_por: User, rol, correo: str, nombre: str = "", paciente=None, relacion: str = ""
) -> tuple[Invitation, str]:
    """Crea la invitación y devuelve (invitación, código en claro).

    El código en claro solo existe en esta respuesta: en la base se guarda su hash.
    """
    code = generate_code()
    while Invitation.objects.filter(codigo_hash=hash_code(code)).exists():
        code = generate_code()

    invitation = Invitation.objects.create(
        correo=correo.lower(),
        nombre=nombre,
        rol_destino=rol,
        paciente=paciente,
        relacion=relacion,
        codigo_hash=hash_code(code),
        creada_por=creada_por,
        expira_en=timezone.now() + timedelta(hours=settings.INVITATION_TTL_HOURS),
    )

    send_mail(
        subject="Tu invitación a DP-Hogar",
        message=(
            f"Hola {nombre or ''}.\n\n{creada_por.nombre} te invitó a DP-Hogar.\n"
            f"Tu código de activación es: {code}\n"
            f"Vence el {timezone.localtime(invitation.expira_en):%d/%m/%Y %H:%M}."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[invitation.correo],
        fail_silently=True,
    )
    return invitation, code


def get_usable_invitation(code: str, *, for_update: bool = False) -> Invitation:
    qs = Invitation.objects.select_related(
        "rol_destino", "creada_por", "paciente__usuario", "creada_por__perfil_doctor"
    )
    if for_update:
        qs = qs.select_for_update(of=("self",))
    invitation = qs.filter(codigo_hash=hash_code(code)).first()

    if invitation is None or invitation.revocada_en:
        raise CodedError(
            "invitation_invalid",
            "No encontramos ese código. Revisa que esté bien escrito o pide uno nuevo.",
            status.HTTP_404_NOT_FOUND,
        )
    if invitation.usada_en:
        raise CodedError(
            "invitation_used",
            "Este código ya se usó para activar una cuenta. Si es tuya, inicia sesión.",
            status.HTTP_409_CONFLICT,
        )
    if invitation.expira_en <= timezone.now():
        raise CodedError(
            "invitation_expired",
            "Este código ya venció. Pide una invitación nueva.",
            status.HTTP_410_GONE,
        )
    return invitation


@transaction.atomic
def activate_invitation(
    *,
    code: str,
    nombre: str,
    password: str,
    telefono: str = "",
    fecha_nacimiento=None,
    especialidad: str = "",
    centro: str = "",
) -> User:
    invitation = get_usable_invitation(code, for_update=True)

    if User.objects.filter(correo__iexact=invitation.correo).exists():
        raise CodedError(
            "email_taken",
            "Ya existe una cuenta con este correo. Inicia sesión con tu contraseña.",
            status.HTTP_409_CONFLICT,
        )

    candidate = User(correo=invitation.correo, nombre=nombre)
    try:
        validate_password(password, user=candidate)
    except DjangoValidationError as error:
        raise serializers.ValidationError({"password": list(error.messages)}) from error

    user = User.objects.create_user(
        correo=invitation.correo,
        password=password,
        nombre=nombre,
        telefono=telefono,
        rol=invitation.rol_destino,
    )

    codigo_rol = invitation.rol_destino.codigo
    if codigo_rol == PACIENTE:
        doctor = getattr(invitation.creada_por, "perfil_doctor", None)
        Patient.objects.create(usuario=user, doctor=doctor, fecha_nacimiento=fecha_nacimiento)
    elif codigo_rol == CUIDADOR:
        PatientCaregiver.objects.create(
            paciente=invitation.paciente,
            cuidador=user,
            relacion=invitation.relacion or "Cuidador",
            fecha_inicio=timezone.localdate(),
        )
    elif codigo_rol == DOCTOR:
        Doctor.objects.create(usuario=user, especialidad=especialidad, centro=centro)

    invitation.usada_por = user
    invitation.usada_en = timezone.now()
    invitation.save(update_fields=["usada_por", "usada_en"])
    return user


def tokens_for(user: User) -> dict:
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


# --- Consentimiento --------------------------------------------------------------------------


def current_consent(patient: Patient) -> Consent | None:
    return (
        patient.consentimientos.filter(
            version_texto=settings.CONSENT_VERSION, retirado_en__isnull=True
        )
        .order_by("-aceptado_en")
        .first()
    )


def has_current_consent(patient: Patient) -> bool:
    return current_consent(patient) is not None


def require_consent(user, patient: Patient) -> None:
    """Pacientes y cuidadores no pueden registrar datos sin el consentimiento vigente."""
    if role_of(user) in (PACIENTE, CUIDADOR) and not has_current_consent(patient):
        raise CodedError(
            "consent_required",
            "Antes de registrar datos hay que aceptar el consentimiento informado vigente.",
            status.HTTP_403_FORBIDDEN,
        )
