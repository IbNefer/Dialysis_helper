import uuid

from django.conf import settings
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import generics, mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Consent, Doctor, Invitation, Role, User
from .permissions import ADMIN, CUIDADOR, PACIENTE, IsAdmin, IsDoctorOrAdmin, role_of
from .serializers import (
    ActivationSerializer,
    ConsentSerializer,
    ConsentStatusSerializer,
    DoctorListSerializer,
    InvitationCodeSerializer,
    InvitationCreatedSerializer,
    InvitationPreviewSerializer,
    InvitationSerializer,
    PasswordChangeSerializer,
    PatientRefSerializer,
    RoleSerializer,
    SessionSerializer,
    UserAdminSerializer,
    UserMeSerializer,
)
from .services import (
    accessible_patients,
    activate_invitation,
    create_invitation,
    current_consent,
    get_usable_invitation,
    tokens_for,
)


class RoleListView(generics.ListAPIView):
    serializer_class = RoleSerializer
    pagination_class = None

    def get_queryset(self):
        return Role.objects.filter(activo=True).order_by("nombre")


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserMeSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.request.user


class PasswordChangeView(APIView):
    @extend_schema(request=PasswordChangeSerializer, responses={204: None}, tags=["accounts"])
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        request.user.set_password(serializer.validated_data["password_nueva"])
        request.user.save(update_fields=["password"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        request=inline_serializer("LogoutRequest", {"refresh": serializers.CharField()}),
        responses={205: None},
        tags=["accounts"],
    )
    def post(self, request):
        refresh_token = request.data.get("refresh")
        if not refresh_token:
            return Response(
                {"error": "El Refresh Token es obligatorio."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            RefreshToken(refresh_token).blacklist()
        except TokenError:
            return Response(
                {"error": "El Refresh Token no es válido o ya fue utilizado."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {"mensaje": "Sesión cerrada correctamente."},
            status=status.HTTP_205_RESET_CONTENT,
        )


# --- Invitaciones (MOV-RF-001) ---------------------------------------------------------------


@extend_schema(tags=["invitaciones"])
class InvitationViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Invitaciones que crea un doctor (pacientes y cuidadores) o un administrador."""

    serializer_class = InvitationSerializer
    permission_classes = [IsDoctorOrAdmin]

    def get_queryset(self):
        qs = Invitation.objects.select_related("rol_destino", "creada_por", "paciente__usuario")
        if getattr(self, "swagger_fake_view", False):
            return qs.none()
        if role_of(self.request.user) != ADMIN:
            qs = qs.filter(creada_por=self.request.user)
        return qs

    @extend_schema(responses={201: InvitationCreatedSerializer})
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        invitation, code = create_invitation(
            creada_por=request.user,
            rol=data["rol_destino"],
            correo=data["correo"],
            nombre=data.get("nombre", ""),
            paciente=data.get("paciente"),
            relacion=data.get("relacion", ""),
        )
        invitation.codigo = code
        return Response(
            InvitationCreatedSerializer(invitation, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(request=None, responses=InvitationSerializer)
    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None):
        invitation = self.get_object()
        if invitation.estado != "pendiente":
            return Response(
                {
                    "code": "invitation_not_pending",
                    "detail": "Solo se revocan invitaciones pendientes.",
                },
                status=status.HTTP_409_CONFLICT,
            )
        invitation.revocada_en = timezone.now()
        invitation.save(update_fields=["revocada_en"])
        return Response(self.get_serializer(invitation).data)


class InvitationValidateView(APIView):
    """Comprueba un código antes de pedir los datos de la cuenta. Público."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "invitations"

    @extend_schema(
        request=InvitationCodeSerializer,
        responses=InvitationPreviewSerializer,
        tags=["invitaciones"],
        description=(
            "Errores: 404 invitation_invalid · 410 invitation_expired · 409 invitation_used"
        ),
    )
    def post(self, request):
        serializer = InvitationCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invitation = get_usable_invitation(serializer.validated_data["codigo"])
        doctor = getattr(invitation.creada_por, "perfil_doctor", None)
        return Response(
            {
                "correo": invitation.correo,
                "nombre": invitation.nombre,
                "rol_destino": invitation.rol_destino.codigo,
                "invitado_por": invitation.creada_por.nombre,
                "centro": getattr(doctor, "centro", ""),
                "paciente_nombre": (
                    invitation.paciente.usuario.nombre if invitation.paciente else None
                ),
                "expira_en": invitation.expira_en,
            }
        )


class InvitationActivateView(APIView):
    """Crea la cuenta a partir de un código de invitación y devuelve la sesión. Público."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "invitations"

    @extend_schema(
        request=ActivationSerializer,
        responses={201: SessionSerializer},
        tags=["invitaciones"],
        description=(
            "Errores: 404 invitation_invalid · 410 invitation_expired · "
            "409 invitation_used · 409 email_taken · 400 validación de contraseña"
        ),
    )
    def post(self, request):
        serializer = ActivationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = activate_invitation(
            code=data["codigo"],
            nombre=data["nombre"],
            password=data["password"],
            telefono=data.get("telefono", ""),
            fecha_nacimiento=data.get("fecha_nacimiento"),
            especialidad=data.get("especialidad", ""),
            centro=data.get("centro", ""),
        )
        return Response(
            {**tokens_for(user), "user": UserMeSerializer(user).data},
            status=status.HTTP_201_CREATED,
        )


# --- Consentimiento informado (MOV-RF-002) ---------------------------------------------------


def _patient_for_consent(request, patient_id):
    """Paciente sobre el que se consulta o acepta el consentimiento."""
    patients = accessible_patients(request.user)
    if patient_id:
        return get_object_or_404(patients, pk=patient_id)
    if role_of(request.user) == PACIENTE:
        return get_object_or_404(patients)
    raise PermissionDenied("Indica el paciente con el parámetro 'paciente'.")


@extend_schema(tags=["consentimiento"])
class ConsentCurrentView(APIView):
    @extend_schema(
        parameters=[OpenApiParameter("paciente", str, description="Obligatorio salvo paciente")],
        responses=ConsentStatusSerializer,
    )
    def get(self, request):
        patient = _patient_for_consent(request, request.query_params.get("paciente"))
        consent = current_consent(patient)
        return Response(
            {
                "paciente": patient.pk,
                "version_vigente": settings.CONSENT_VERSION,
                "aceptado": consent is not None,
                "aceptado_en": consent.aceptado_en if consent else None,
                "aceptado_por": consent.aceptado_por.nombre if consent else None,
            }
        )


@extend_schema(tags=["consentimiento"])
class ConsentViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """Historial y aceptación del consentimiento. Aceptan el paciente o su cuidador."""

    serializer_class = ConsentSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter("paciente", OpenApiTypes.UUID, description="Filtra por paciente")
        ]
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        qs = Consent.objects.filter(
            paciente__in=accessible_patients(self.request.user)
        ).select_related("aceptado_por")
        if paciente := self.request.query_params.get("paciente"):
            try:
                qs = qs.filter(paciente_id=uuid.UUID(paciente))
            except ValueError:
                raise ValidationError(
                    {"paciente": ["Identificador de paciente no válido."]}
                ) from None
        return qs

    def create(self, request, *args, **kwargs):
        if role_of(request.user) not in (PACIENTE, CUIDADOR):
            raise PermissionDenied("Solo el paciente o su cuidador aceptan el consentimiento.")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        chosen = serializer.validated_data.get("paciente")
        patient = _patient_for_consent(request, chosen.pk if chosen else None)
        existing = current_consent(patient)
        if existing:
            return Response(self.get_serializer(existing).data, status=status.HTTP_200_OK)
        consent = serializer.save(
            paciente=patient, aceptado_por=request.user, aceptado_en=timezone.now()
        )
        return Response(self.get_serializer(consent).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=PatientRefSerializer, responses={204: None})
    @action(detail=False, methods=["post"])
    def withdraw(self, request):
        if role_of(request.user) not in (PACIENTE, CUIDADOR):
            raise PermissionDenied("Solo el paciente o su cuidador retiran el consentimiento.")
        patient = _patient_for_consent(request, request.data.get("paciente"))
        patient.consentimientos.filter(retirado_en__isnull=True).update(retirado_en=timezone.now())
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Administración --------------------------------------------------------------------------


@extend_schema(tags=["administracion"])
class UserAdminViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = UserAdminSerializer
    permission_classes = [IsAdmin]
    http_method_names = ["get", "patch", "head", "options"]

    @extend_schema(parameters=[OpenApiParameter("rol", str), OpenApiParameter("q", str)])
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        qs = User.objects.select_related("rol").order_by("nombre")
        if rol := self.request.query_params.get("rol"):
            qs = qs.filter(rol__codigo=rol)
        if q := self.request.query_params.get("q"):
            qs = qs.filter(nombre__icontains=q) | qs.filter(correo__icontains=q)
        return qs

    def perform_update(self, serializer):
        if (
            serializer.instance == self.request.user
            and serializer.validated_data.get("activo", True) is False
        ):
            raise PermissionDenied("No puedes desactivar tu propia cuenta.")
        serializer.save()


@extend_schema(tags=["administracion"])
class DoctorListView(generics.ListAPIView):
    serializer_class = DoctorListSerializer
    permission_classes = [IsDoctorOrAdmin]

    def get_queryset(self):
        return (
            Doctor.objects.select_related("usuario")
            .filter(usuario__activo=True)
            # El nombre no puede ser "pacientes": choca con el related_name de Patient.doctor.
            .annotate(total_pacientes=Count("pacientes", filter=Q(pacientes__activo=True)))
            .order_by("usuario__nombre")
        )
