import hashlib
import secrets
from datetime import timedelta

from django.core.mail import send_mail
from django.utils import timezone
from django.db import transaction
from rest_framework.permissions import AllowAny
from rest_framework.exceptions import ValidationError
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated, BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from drf_spectacular.utils import extend_schema, OpenApiResponse

from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError

from .models import Role, User, Doctor, Patient, Invitation
from .serializers import (
    RoleSerializer,
    UserMeSerializer,
    InvitationCreateSerializer,
    InvitationValidateSerializer,
    RegisterSerializer,
    LogoutSerializer
)


class RoleListView(generics.ListAPIView):

    serializer_class = RoleSerializer

    def get_queryset(self):
        return Role.objects.filter(
            activo=True
        ).order_by("nombre")


class MeView(generics.RetrieveUpdateAPIView):

    serializer_class = UserMeSerializer
    permission_classes = [IsAuthenticated]

    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.request.user

class LogoutView(APIView):

    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=LogoutSerializer,
        responses={
            205: OpenApiResponse(
                description="Sesión cerrada correctamente."
            ),
            400: OpenApiResponse(
                description="Refresh Token inválido o ausente."
            ),
        },
    )
    def post(self, request):

        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        refresh_token = serializer.validated_data["refresh"]

        try:
            token = RefreshToken(refresh_token)
            token.blacklist()

            return Response(
                {"mensaje": "Sesión cerrada correctamente."},
                status=status.HTTP_205_RESET_CONTENT
            )

        except TokenError:
            return Response(
                {"error": "El Refresh Token no es válido o ya fue utilizado."},
                status=status.HTTP_400_BAD_REQUEST
            )


class CanCreateInvitation(BasePermission):

    message = "No tienes permiso para crear invitaciones."

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.rol.codigo in [
                "administrador",
                "doctor",
            ]
        )


class InvitationCreateView(generics.CreateAPIView):

    serializer_class = InvitationCreateSerializer

    permission_classes = [
        IsAuthenticated,
        CanCreateInvitation,
    ]

    def perform_create(self, serializer):

        # Generar código seguro
        codigo = secrets.token_urlsafe(32)

        # Guardar únicamente el hash
        codigo_hash = hashlib.sha256(
            codigo.encode("utf-8")
        ).hexdigest()

        # Fecha de expiración: 48 horas
        expira_en = timezone.now() + timedelta(hours=48)

        # Crear invitación
        invitacion = serializer.save(
            creada_por=self.request.user,
            codigo_hash=codigo_hash,
            expira_en=expira_en,
        )

        # Enviar correo
        mensaje = (
            f"Has recibido una invitación para registrarte en DP-Hogar.\n\n"
            f"Tu código de invitación es:\n{codigo}\n\n"
            f"Este código expirará el: {expira_en.strftime('%d/%m/%Y %H:%M')}.\n\n"
            "Si no solicitaste esta invitación, puedes ignorar este correo."
        )

        send_mail(
            subject="Invitación a DP-Hogar",
            message=mensaje,
            from_email=None,
            recipient_list=[invitacion.correo],
            fail_silently=False,
        )

def obtener_invitacion_valida(codigo, bloquear=False):

    codigo_hash = hashlib.sha256(
        codigo.encode("utf-8")
    ).hexdigest()

    queryset = Invitation.objects.select_related(
        "rol_destino",
        "creada_por__rol"
    )

    if bloquear:
        queryset = queryset.select_for_update()

    try:
        invitacion = queryset.get(
            codigo_hash=codigo_hash
        )

    except Invitation.DoesNotExist:
        raise ValidationError({
            "codigo": "El código de invitación no es válido."
        })

    if invitacion.usada_en is not None:
        raise ValidationError({
            "codigo": "Esta invitación ya fue utilizada."
        })

    if invitacion.expira_en <= timezone.now():
        raise ValidationError({
            "codigo": "La invitación ha expirado."
        })

    return invitacion


class InvitationValidateView(APIView):

    permission_classes = [AllowAny]

    @extend_schema(
        request=InvitationValidateSerializer,
        responses={
            200: OpenApiResponse(
                description="Código de invitación válido."
            )
        }
    )
    def post(self, request):

        serializer = InvitationValidateSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        invitacion = obtener_invitacion_valida(
            serializer.validated_data["codigo"]
        )

        return Response({
            "valida": True,
            "correo": invitacion.correo,
            "rol": invitacion.rol_destino.codigo,
            "nombre_rol": invitacion.rol_destino.nombre,
            "expira_en": invitacion.expira_en,
        }, status=status.HTTP_200_OK)



class RegisterView(APIView):

    permission_classes = [AllowAny]

    @extend_schema(
        request=RegisterSerializer,
        responses={
            201: OpenApiResponse(
                description="Cuenta registrada correctamente."
            ),
            400: OpenApiResponse(
                description="Datos inválidos o invitación no válida."
            ),
        },
    )

    def post(self, request):

        serializer = RegisterSerializer(
            data=request.data
         )

        serializer.is_valid(raise_exception=True)

        datos = serializer.validated_data

        with transaction.atomic():

            # Volver a comprobar la invitación y bloquear
            # su registro mientras se completa la operación.
            invitacion = obtener_invitacion_valida(
                datos["codigo"],
                bloquear=True
            )

            rol = invitacion.rol_destino

            # Validar la contraseña utilizando los validadores de Django
            usuario_temporal = User(
                correo=invitacion.correo,
                nombre=datos["nombre"],
            )

            try:
                validate_password(
                    datos["password"],
                    user=usuario_temporal,
                )

            except DjangoValidationError as error:
                raise ValidationError({
                    "password": error.messages
                })

            # Validar los campos específicos del rol
            if rol.codigo == "doctor":

                if not datos.get("especialidad"):
                    raise ValidationError({
                        "especialidad": "Este campo es obligatorio para los doctores."
                    })

                if not datos.get("centro"):
                    raise ValidationError({
                        "centro": "Este campo es obligatorio para los doctores."
                    })

        # Comprobar nuevamente que el correo no esté registrado
            if User.objects.filter(
                correo__iexact=invitacion.correo
            ).exists():

                raise ValidationError({
                    "correo": "Ya existe una cuenta registrada con este correo."
                })

        # Crear usuario con el correo y rol de la invitación
            usuario = User.objects.create_user(
                correo=invitacion.correo,
                password=datos["password"],
                nombre=datos["nombre"],
                telefono=datos.get("telefono", ""),
                rol=rol,
            )

        # Crear perfil según el rol
            if rol.codigo == "doctor":

                Doctor.objects.create(
                    usuario=usuario,
                    especialidad=datos["especialidad"],
                    centro=datos["centro"],
                )

            elif rol.codigo == "paciente":

                doctor_asignado = None

                if invitacion.creada_por.rol.codigo == "doctor":

                    try:
                        doctor_asignado = (
                            invitacion.creada_por.perfil_doctor
                        )

                    except Doctor.DoesNotExist:
                        doctor_asignado = None

                Patient.objects.create(
                    usuario=usuario,
                    doctor=doctor_asignado,
                    fecha_nacimiento=datos.get("fecha_nacimiento"),
                )

            # Para cuidadores, la asociación con un paciente
            # se realizará mediante un proceso independiente.

            # Marcar invitación como utilizada
            invitacion.usada_en = timezone.now()
            invitacion.usada_por = usuario

            invitacion.save(
                update_fields=[
                    "usada_en",
                    "usada_por",
                ]
            )

        return Response({
             "mensaje": "La cuenta ha sido registrada correctamente.",
            "usuario": {
                "id": str(usuario.id),
                "correo": usuario.correo,
                "nombre": usuario.nombre,
                "rol": rol.codigo,
            }
        }, status=status.HTTP_201_CREATED)
