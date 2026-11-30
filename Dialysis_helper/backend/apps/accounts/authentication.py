"""Inicio y cierre de sesión.

Dos clientes, dos formas de guardar el refresh:
- App móvil (paciente, cuidador): `token/` devuelve {access, refresh} en el cuerpo, igual que
  antes. `token/refresh/` y `logout/` reciben el refresh en el cuerpo.
- Panel web (doctor, administrador): `token/` pide el segundo factor y `token/verify/` entrega
  el access en el cuerpo y el refresh en una cookie HttpOnly limitada a /api/accounts/.
  `token/refresh/` y `logout/` usan esa cookie y exigen el token CSRF (cabecera X-CSRFToken).
"""

from django.conf import settings
from django.contrib.auth import authenticate
from django.middleware.csrf import get_token
from django.utils import timezone
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.authentication import CSRFCheck
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings as jwt_settings
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.exceptions import CodedError

from . import mfa
from .models import User
from .serializers import UserMeSerializer
from .services import tokens_for

# --- Utilidades de la cookie ------------------------------------------------------------------


def set_refresh_cookie(response: Response, refresh: str) -> None:
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        refresh,
        max_age=int(jwt_settings.REFRESH_TOKEN_LIFETIME.total_seconds()),
        httponly=True,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite="Lax",
        path=settings.REFRESH_COOKIE_PATH,
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        settings.REFRESH_COOKIE_NAME, path=settings.REFRESH_COOKIE_PATH, samesite="Lax"
    )


def enforce_csrf(request) -> None:
    """Misma comprobación que SessionAuthentication: cookie csrftoken + cabecera X-CSRFToken."""
    check = CSRFCheck(lambda _request: None)
    check.process_request(request._request)
    reason = check.process_view(request._request, None, (), {})
    if reason:
        raise PermissionDenied(f"Falta o no coincide el token CSRF ({reason}).")


def web_session_response(user, *, status_code=status.HTTP_200_OK) -> Response:
    """Sesión del panel: access en el cuerpo, refresh en cookie HttpOnly y cookie CSRF."""
    refresh = RefreshToken.for_user(user)
    response = Response(
        {"access": str(refresh.access_token), "user": UserMeSerializer(user).data},
        status=status_code,
    )
    set_refresh_cookie(response, str(refresh))
    return response


def challenge_payload(user) -> dict:
    challenge, token = mfa.start_challenge(user)
    return {
        "mfa_requerido": True,
        "mfa_configurado": user.mfa_activo,
        "desafio": token,
        "expira_en": challenge.expira_en,
    }


# --- Serializadores (documentación y validación) ---------------------------------------------


class LoginSerializer(serializers.Serializer):
    correo = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False)


LoginResponse = inline_serializer(
    "LoginResponse",
    {
        "access": serializers.CharField(required=False, help_text="Solo paciente y cuidador"),
        "refresh": serializers.CharField(required=False, help_text="Solo paciente y cuidador"),
        "mfa_requerido": serializers.BooleanField(required=False),
        "mfa_configurado": serializers.BooleanField(required=False),
        "desafio": serializers.CharField(required=False, help_text="Token del reto MFA"),
        "expira_en": serializers.DateTimeField(required=False),
    },
)


class ChallengeSerializer(serializers.Serializer):
    desafio = serializers.CharField()


class VerifySerializer(ChallengeSerializer):
    codigo = serializers.RegexField(r"^\d{6}$", error_messages={"invalid": "Son 6 dígitos."})


WebSessionSerializer = inline_serializer(
    "WebSession", {"access": serializers.CharField(), "user": UserMeSerializer()}
)


# --- Vistas -----------------------------------------------------------------------------------


class PublicAuthView(APIView):
    """Vista pública de autenticación. Sin autenticadores DRF convertiría los 401 en 403."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get_authenticate_header(self, request):
        return 'Bearer realm="api"'


class LoginView(PublicAuthView):
    """Paso 1. Paciente y cuidador reciben los tokens; el equipo de salud, un reto MFA."""

    throttle_scope = "login"

    @extend_schema(request=LoginSerializer, responses=LoginResponse, tags=["accounts"])
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request,
            correo=serializer.validated_data["correo"].lower(),
            password=serializer.validated_data["password"],
        )
        if user is None or not user.is_active:
            raise AuthenticationFailed(
                "No se encontró una cuenta activa con estas credenciales.",
                code="no_active_account",
            )
        if mfa.requires_mfa(user):
            return Response(challenge_payload(user))
        user.last_login = timezone.now()
        user.save(update_fields=["last_login"])
        return Response(tokens_for(user))


class MfaSetupView(PublicAuthView):
    """Alta del segundo factor: secreto y QR para la app de autenticación."""

    throttle_scope = "mfa"

    @extend_schema(
        request=ChallengeSerializer,
        responses=inline_serializer(
            "MfaSetup",
            {
                "secreto": serializers.CharField(),
                "uri": serializers.CharField(),
                "qr_svg": serializers.CharField(),
            },
        ),
        tags=["accounts"],
        description="Errores: 401 mfa_challenge_invalid · 409 mfa_already_configured",
    )
    def post(self, request):
        serializer = ChallengeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(mfa.provisioning(serializer.validated_data["desafio"]))


class VerifyView(PublicAuthView):
    """Paso 2 del equipo de salud: código de 6 dígitos → sesión web."""

    throttle_scope = "mfa"

    @extend_schema(
        request=VerifySerializer,
        responses=WebSessionSerializer,
        tags=["accounts"],
        description=(
            "El refresh llega en la cookie HttpOnly. Errores: 400 mfa_code_invalid · "
            "401 mfa_challenge_invalid · 401 mfa_too_many_attempts"
        ),
    )
    def post(self, request):
        serializer = VerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = mfa.verify_challenge(
            serializer.validated_data["desafio"], serializer.validated_data["codigo"]
        )
        get_token(request._request)  # pide al middleware que envíe la cookie CSRF
        return web_session_response(user)


class RefreshView(PublicAuthView):
    """Renueva el access. Cuerpo {refresh} (app) o cookie + CSRF (web). Rota el refresh."""

    @extend_schema(
        request=inline_serializer(
            "RefreshRequest", {"refresh": serializers.CharField(required=False)}
        ),
        responses=inline_serializer(
            "RefreshResponse",
            {
                "access": serializers.CharField(),
                "refresh": serializers.CharField(
                    required=False, help_text="Solo si vino en el cuerpo"
                ),
            },
        ),
        tags=["accounts"],
    )
    def post(self, request):
        body_token = request.data.get("refresh")
        if body_token:
            serializer = TokenRefreshSerializer(data={"refresh": body_token})
            try:
                serializer.is_valid(raise_exception=True)
            except TokenError as error:
                raise InvalidToken(error.args[0]) from error
            return Response(serializer.validated_data)

        cookie = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
        if not cookie:
            raise CodedError(
                "session_missing", "No hay una sesión abierta.", status.HTTP_401_UNAUTHORIZED
            )
        enforce_csrf(request)
        serializer = TokenRefreshSerializer(data={"refresh": cookie})
        try:
            serializer.is_valid(raise_exception=True)
            user = User.objects.get(
                pk=RefreshToken(serializer.validated_data["refresh"])["user_id"]
            )
            if not (user.is_active and mfa.requires_mfa(user)):
                raise AuthenticationFailed("Cuenta inactiva o sin acceso al panel.")
        except (TokenError, AuthenticationFailed, User.DoesNotExist, KeyError):
            response = Response(
                {"code": "session_expired", "detail": "La sesión expiró. Inicia sesión otra vez."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
            clear_refresh_cookie(response)
            return response
        data = serializer.validated_data
        response = Response({"access": data["access"]})
        set_refresh_cookie(response, data["refresh"])
        return response


class LogoutView(PublicAuthView):
    """Invalida el refresh (cuerpo o cookie). Responde 205."""

    @extend_schema(
        request=inline_serializer(
            "LogoutRequest", {"refresh": serializers.CharField(required=False)}
        ),
        responses={205: None},
        tags=["accounts"],
    )
    def post(self, request):
        body_token = request.data.get("refresh")
        token = body_token or request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
        if not token:
            return Response(
                {"error": "El Refresh Token es obligatorio."}, status=status.HTTP_400_BAD_REQUEST
            )
        if not body_token:
            enforce_csrf(request)
        response = Response(
            {"mensaje": "Sesión cerrada correctamente."}, status=status.HTTP_205_RESET_CONTENT
        )
        try:
            RefreshToken(token).blacklist()
        except TokenError:
            if body_token:
                return Response(
                    {"error": "El Refresh Token no es válido o ya fue utilizado."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        clear_refresh_cookie(response)
        return response
