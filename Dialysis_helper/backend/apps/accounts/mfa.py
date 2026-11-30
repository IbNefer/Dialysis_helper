"""Segundo factor (TOTP) para doctores y administradores.

Flujo:
1. POST token/ con correo y contraseña → si el rol es del equipo de salud no se entregan
   tokens: se crea un reto (OtpChallenge) y se devuelve su token en claro.
2. Si el usuario aún no tiene app de autenticación, POST mfa/setup/ con ese token devuelve
   el secreto y el QR para darla de alta.
3. POST token/verify/ con el token del reto y el código de 6 dígitos → sesión.

Pacientes y cuidadores (app móvil) siguen entrando solo con contraseña.
"""

import hashlib
import hmac
import secrets
from datetime import timedelta

import pyotp
import segno
from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import status
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.core.exceptions import CodedError

from .models import OtpChallenge, User
from .permissions import ADMIN, DOCTOR, role_of

STAFF_ROLES = (DOCTOR, ADMIN)


def requires_mfa(user: User) -> bool:
    """El segundo factor es obligatorio para quien entra al panel clínico."""
    return role_of(user) in STAFF_ROLES


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_challenge(user: User) -> tuple[OtpChallenge, str]:
    """Crea un reto para el usuario y devuelve (reto, token en claro)."""
    # Un usuario solo tiene un reto vivo: los anteriores dejan de servir.
    OtpChallenge.objects.filter(usuario=user, usado_en__isnull=True).update(usado_en=timezone.now())
    token = secrets.token_urlsafe(32)
    challenge = OtpChallenge.objects.create(
        usuario=user,
        token_hash=_hash(token),
        expira_en=timezone.now() + timedelta(minutes=settings.MFA_CHALLENGE_TTL_MINUTES),
    )
    return challenge, token


def _get_challenge(token: str) -> OtpChallenge:
    challenge = (
        OtpChallenge.objects.select_related("usuario__rol")
        .filter(token_hash=_hash(token or ""))
        .first()
    )
    if (
        challenge is None
        or challenge.usado_en is not None
        or challenge.expira_en <= timezone.now()
        or not challenge.usuario.is_active
    ):
        raise CodedError(
            "mfa_challenge_invalid",
            "La verificación venció. Inicia sesión otra vez.",
            status.HTTP_401_UNAUTHORIZED,
        )
    return challenge


def provisioning(token: str) -> dict:
    """Secreto y QR para dar de alta la app de autenticación (solo si aún no la tiene)."""
    challenge = _get_challenge(token)
    user = challenge.usuario
    if user.mfa_activo:
        raise CodedError(
            "mfa_already_configured",
            "Tu cuenta ya tiene una app de autenticación. Escribe el código que muestra.",
            status.HTTP_409_CONFLICT,
        )
    if not challenge.secreto_pendiente:
        challenge.secreto_pendiente = pyotp.random_base32()
        challenge.save(update_fields=["secreto_pendiente"])
    uri = pyotp.TOTP(challenge.secreto_pendiente).provisioning_uri(
        name=user.correo, issuer_name=settings.MFA_ISSUER
    )
    qr = segno.make(uri, error="m").svg_inline(scale=5, border=2, dark="#0B2A26")
    return {"secreto": challenge.secreto_pendiente, "uri": uri, "qr_svg": qr}


def demo_code_accepted(code: str) -> bool:
    """El código de demostración solo vale en desarrollo (DEBUG) y si está configurado."""
    demo = settings.MFA_DEMO_CODE
    return bool(settings.DEBUG and demo and hmac.compare_digest(code, demo))


def _totp_step(secret: str, code: str, last_step: int | None) -> int | None:
    """Paso de tiempo válido para el código (±1 paso de 30 s), o None. Rechaza repeticiones."""
    totp = pyotp.TOTP(secret)
    now = timezone.now()
    for offset in (0, -1, 1):
        moment = now + timedelta(seconds=30 * offset)
        step = totp.timecode(moment)
        if hmac.compare_digest(totp.at(moment), code):
            return None if last_step is not None and step <= last_step else step
    return None


def verify_challenge(token: str, code: str) -> User:
    """Valida el código del reto. Si es el alta, activa el segundo factor del usuario.

    Sin transacción a propósito: un intento fallido debe quedar contado aunque se responda error.
    """
    challenge = _get_challenge(token)
    user = challenge.usuario
    code = (code or "").strip()

    if challenge.intentos >= settings.MFA_MAX_ATTEMPTS:
        raise CodedError(
            "mfa_too_many_attempts",
            "Demasiados intentos. Inicia sesión otra vez.",
            status.HTTP_401_UNAUTHORIZED,
        )

    enrolling = not user.mfa_activo
    secret = challenge.secreto_pendiente if enrolling else user.mfa_secreto
    if enrolling and not secret:
        raise CodedError(
            "mfa_setup_required",
            "Primero configura tu app de autenticación.",
            status.HTTP_400_BAD_REQUEST,
        )

    step = _totp_step(secret, code, None if enrolling else user.mfa_ultimo_paso)
    # El código de demostración nunca sirve para el alta: solo para cuentas ya configuradas.
    if step is None and not (not enrolling and demo_code_accepted(code)):
        OtpChallenge.objects.filter(pk=challenge.pk).update(intentos=F("intentos") + 1)
        raise CodedError(
            "mfa_code_invalid",
            "El código no es correcto. Revisa e inténtalo otra vez.",
            status.HTTP_400_BAD_REQUEST,
        )

    # Marcar el reto como usado solo una vez, aunque lleguen dos peticiones a la vez.
    if not OtpChallenge.objects.filter(pk=challenge.pk, usado_en__isnull=True).update(
        usado_en=timezone.now()
    ):
        raise CodedError(
            "mfa_challenge_invalid",
            "La verificación venció. Inicia sesión otra vez.",
            status.HTTP_401_UNAUTHORIZED,
        )

    fields = []
    if enrolling:
        user.mfa_secreto = secret
        user.mfa_activo = True
        fields += ["mfa_secreto", "mfa_activo"]
    if step is not None:
        user.mfa_ultimo_paso = step
        fields.append("mfa_ultimo_paso")
    user.last_login = timezone.now()
    user.save(update_fields=[*fields, "last_login"])
    return user


@transaction.atomic
def reset_mfa(user: User) -> None:
    """Quita el segundo factor y cierra las sesiones abiertas: el próximo login pide el alta."""
    user.mfa_activo = False
    user.mfa_secreto = ""
    user.mfa_ultimo_paso = None
    user.save(update_fields=["mfa_activo", "mfa_secreto", "mfa_ultimo_paso"])
    OtpChallenge.objects.filter(usuario=user, usado_en__isnull=True).update(usado_en=timezone.now())
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)
