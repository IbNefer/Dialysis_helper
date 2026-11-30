from datetime import timedelta

from django.conf import settings
from django.db.models import Count, Exists, Max, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Consent
from apps.accounts.permissions import (
    ADMIN,
    CUIDADOR,
    DOCTOR,
    PACIENTE,
    IsDoctorOrAdmin,
    role_of,
)
from apps.accounts.services import accessible_patients, require_consent

from . import services
from .models import (
    Alert,
    ClinicalThresholds,
    DialysisExchange,
    FluidIntake,
    Prescription,
    Symptom,
    VitalSign,
)
from .serializers import (
    AlertSerializer,
    AttendSerializer,
    DashboardSerializer,
    ExchangeSerializer,
    FluidIntakeSerializer,
    HistoryPointSerializer,
    PatientDetailSerializer,
    PatientListSerializer,
    PrescriptionSerializer,
    SummarySerializer,
    SymptomSerializer,
    ThresholdsSerializer,
    VitalSignSerializer,
)

DATE_FILTERS = [
    OpenApiParameter("desde", str, description="Fecha u hora ISO 8601 (incluida)"),
    OpenApiParameter("hasta", str, description="Fecha u hora ISO 8601 (incluida)"),
]


def _parse_bound(value: str | None, *, end: bool):
    if not value:
        return None
    # Primero la fecha sola: en Django 5 parse_datetime también acepta "AAAA-MM-DD" (medianoche),
    # y "hasta=AAAA-MM-DD" debe incluir el día completo.
    day = parse_date(value) if len(value) == 10 else None
    if day is not None:
        start, finish = services.day_bounds(day)
        return finish if end else start
    moment = parse_datetime(value)
    if moment:
        return moment if timezone.is_aware(moment) else timezone.make_aware(moment)
    day = parse_date(value)
    if day is None:
        raise ValidationError({"desde" if not end else "hasta": "Usa el formato AAAA-MM-DD."})
    start, finish = services.day_bounds(day)
    return finish if end else start


def filter_by_dates(qs, params, field="fecha_hora"):
    if start := _parse_bound(params.get("desde"), end=False):
        qs = qs.filter(**{f"{field}__gte": start})
    if finish := _parse_bound(params.get("hasta"), end=True):
        qs = qs.filter(**{f"{field}__lte": finish})
    return qs


def annotated_patients(user):
    consent = Consent.objects.filter(
        paciente=OuterRef("pk"),
        version_texto=settings.CONSENT_VERSION,
        retirado_en__isnull=True,
    )
    return accessible_patients(user).annotate(
        alertas_pendientes=Count(
            "alertas", filter=Q(alertas__atendida_en__isnull=True), distinct=True
        ),
        alertas_urgentes=Count(
            "alertas",
            filter=Q(alertas__atendida_en__isnull=True, alertas__severidad=Alert.Severidad.URGENTE),
            distinct=True,
        ),
        ultimo_intercambio=Max("intercambios__fecha_hora"),
        consentimiento_vigente=Exists(consent),
    )


# --- Pacientes -------------------------------------------------------------------------------


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("q", str, description="Busca por nombre o correo"),
            OpenApiParameter("activo", bool),
            OpenApiParameter("con_alertas", bool, description="Solo con alertas pendientes"),
        ]
    )
)
@extend_schema(tags=["pacientes"])
class PatientViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Pacientes visibles para el usuario según su rol.

    Doctor: sus pacientes. Administrador: todos. Paciente: él mismo. Cuidador: a quienes cuida.
    """

    http_method_names = ["get", "patch", "post", "head", "options"]

    def get_serializer_class(self):
        return PatientListSerializer if self.action == "list" else PatientDetailSerializer

    def get_queryset(self):
        qs = annotated_patients(self.request.user).prefetch_related("cuidadores__cuidador")
        params = self.request.query_params
        if q := params.get("q"):
            qs = qs.filter(Q(usuario__nombre__icontains=q) | Q(usuario__correo__icontains=q))
        if (activo := params.get("activo")) in ("true", "false"):
            qs = qs.filter(activo=activo == "true")
        if params.get("con_alertas") == "true":
            qs = qs.filter(alertas_pendientes__gt=0)
        return qs.order_by("-alertas_urgentes", "-alertas_pendientes", "usuario__nombre")

    def perform_update(self, serializer):
        role = role_of(self.request.user)
        if role not in (DOCTOR, ADMIN):
            raise PermissionDenied("Solo el equipo de salud edita los datos del paciente.")
        if "doctor" in serializer.validated_data and role != ADMIN:
            raise PermissionDenied("Solo un administrador reasigna el doctor.")
        serializer.save()

    @extend_schema(responses=DashboardSerializer)
    @action(detail=True)
    def dashboard(self, request, pk=None):
        return Response(services.build_dashboard(self.get_object()))

    @extend_schema(
        parameters=[
            OpenApiParameter("dias", int, description="Días hacia atrás (1–90, por defecto 30)")
        ],
        responses=HistoryPointSerializer(many=True),
    )
    @action(detail=True)
    def history(self, request, pk=None):
        try:
            days = max(1, min(90, int(request.query_params.get("dias", 30))))
        except ValueError as error:
            raise ValidationError({"dias": "Debe ser un número entero."}) from error
        return Response(
            HistoryPointSerializer(services.build_history(self.get_object(), days), many=True).data
        )

    @extend_schema(request=None, responses={204: None})
    @action(
        detail=True,
        methods=["post"],
        url_path=r"caregivers/(?P<link_id>[0-9a-f-]+)/deactivate",
        permission_classes=[IsDoctorOrAdmin],
    )
    def deactivate_caregiver(self, request, pk=None, link_id=None):
        link = get_object_or_404(self.get_object().cuidadores, pk=link_id)
        link.activo = False
        link.fecha_fin = timezone.localdate()
        link.save(update_fields=["activo", "fecha_fin"])
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["pacientes"], responses=DashboardSerializer)
class MyDashboardView(APIView):
    """Atajo para la app del paciente: su propio resumen del día."""

    def get(self, request):
        if role_of(request.user) != PACIENTE:
            raise PermissionDenied(
                "Este atajo es solo para pacientes. Usa /patients/{id}/dashboard/."
            )
        patient = get_object_or_404(accessible_patients(request.user))
        return Response(services.build_dashboard(patient))


# --- Registros clínicos por paciente ---------------------------------------------------------


class PatientRecordViewSet(viewsets.ModelViewSet):
    """Base de los registros que cargan el paciente o su cuidador.

    - Leen: todos los que tienen acceso al paciente.
    - Crean: paciente y cuidador, con el consentimiento vigente aceptado.
    - Editan o borran: solo quien lo registró y dentro de la ventana de corrección.
    """

    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    model = None

    def get_patient(self):
        if not hasattr(self, "_patient"):
            self._patient = get_object_or_404(
                accessible_patients(self.request.user), pk=self.kwargs["patient_pk"]
            )
        return self._patient

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.model.objects.none()
        qs = self.model.objects.filter(paciente=self.get_patient()).select_related("registrado_por")
        return filter_by_dates(qs, self.request.query_params)

    @extend_schema(parameters=DATE_FILTERS)
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def _check_can_write(self):
        if role_of(self.request.user) not in (PACIENTE, CUIDADOR):
            raise PermissionDenied("Los registros los cargan el paciente o su cuidador.")
        require_consent(self.request.user, self.get_patient())

    def _check_can_modify(self, instance):
        self._check_can_write()
        if instance.registrado_por_id != self.request.user.pk:
            raise PermissionDenied("Solo quien hizo el registro puede corregirlo.")
        window = timedelta(hours=settings.CLINICAL_EDIT_WINDOW_HOURS)
        if timezone.now() - instance.creado_en > window:
            raise PermissionDenied(
                f"Los registros solo se corrigen en las primeras "
                f"{settings.CLINICAL_EDIT_WINDOW_HOURS} horas."
            )

    def perform_create(self, serializer):
        self._check_can_write()
        record = serializer.save(paciente=self.get_patient(), registrado_por=self.request.user)
        services.evaluate(record)

    def perform_update(self, serializer):
        self._check_can_modify(serializer.instance)
        record = serializer.save()
        services.evaluate(record)

    def perform_destroy(self, instance):
        self._check_can_modify(instance)
        Alert.objects.filter(origen_id=instance.pk, atendida_en__isnull=True).delete()
        instance.delete()


@extend_schema(tags=["intercambios"])
class ExchangeViewSet(PatientRecordViewSet):
    model = DialysisExchange
    serializer_class = ExchangeSerializer

    def get_queryset(self):
        return super().get_queryset().select_related("paciente__usuario")


@extend_schema(tags=["signos-vitales"])
class VitalSignViewSet(PatientRecordViewSet):
    model = VitalSign
    serializer_class = VitalSignSerializer


@extend_schema(tags=["liquidos"])
class FluidIntakeViewSet(PatientRecordViewSet):
    model = FluidIntake
    serializer_class = FluidIntakeSerializer


@extend_schema(tags=["sintomas"])
class SymptomViewSet(PatientRecordViewSet):
    model = Symptom
    serializer_class = SymptomSerializer


# --- Configuración clínica del paciente (doctor) ---------------------------------------------


class PatientSettingView(generics.RetrieveUpdateAPIView):
    """Un objeto por paciente: lo leen todos los que tienen acceso, lo edita el doctor."""

    http_method_names = ["get", "put", "patch", "head", "options"]
    model = None
    author_field = ""

    def get_patient(self):
        return get_object_or_404(
            accessible_patients(self.request.user), pk=self.kwargs["patient_pk"]
        )

    def get_object(self):
        patient = self.get_patient()
        instance = self.model.objects.filter(paciente=patient).first()
        if instance is None:
            if self.request.method == "GET":
                return None
            instance = self.model(paciente=patient)
        return instance

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance is None:
            empty = self.empty_response()
            if empty is None:
                return Response(status=status.HTTP_204_NO_CONTENT)
            return Response(empty)
        return Response(self.get_serializer(instance).data)

    def empty_response(self):
        return None

    def update(self, request, *args, **kwargs):
        if role_of(request.user) not in (DOCTOR, ADMIN):
            raise PermissionDenied("Solo el equipo de salud modifica esta configuración.")
        instance = self.get_object()
        partial = kwargs.pop("partial", False) or instance._state.adding
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save(paciente=instance.paciente, **{self.author_field: request.user})
        return Response(serializer.data)


@extend_schema(tags=["pacientes"])
class PrescriptionView(PatientSettingView):
    """Pauta de diálisis vigente. GET responde 204 si aún no se definió."""

    model = Prescription
    serializer_class = PrescriptionSerializer
    author_field = "actualizada_por"


@extend_schema(tags=["pacientes"])
class ThresholdsView(PatientSettingView):
    """Rangos de alerta del paciente. Los campos vacíos usan los valores por defecto."""

    model = ClinicalThresholds
    serializer_class = ThresholdsSerializer
    author_field = "actualizado_por"

    def empty_response(self):
        patient = self.get_patient()
        return {
            **{field: None for field in services.RANGE_FIELDS},
            "actualizado_en": None,
            "efectivos": services.effective_ranges(patient),
        }


# --- Vistas transversales (panel del doctor) -------------------------------------------------


@extend_schema(
    tags=["intercambios"],
    parameters=[
        *DATE_FILTERS,
        OpenApiParameter("paciente", str),
        OpenApiParameter("aspecto", str, description="claro, turbio, sanguinolento, fibrina"),
    ],
)
class ExchangeFeedView(generics.ListAPIView):
    """Intercambios recientes de todos los pacientes visibles (vista 'Sesiones' de la web)."""

    serializer_class = ExchangeSerializer

    def get_queryset(self):
        qs = DialysisExchange.objects.filter(
            paciente__in=accessible_patients(self.request.user)
        ).select_related("paciente__usuario", "registrado_por")
        params = self.request.query_params
        if paciente := params.get("paciente"):
            qs = qs.filter(paciente_id=paciente)
        if aspecto := params.get("aspecto"):
            qs = qs.filter(aspecto_efluente=aspecto)
        return filter_by_dates(qs, params)


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("estado", str, description="pendiente (por defecto), atendida, todas"),
            OpenApiParameter("severidad", str, description="info, attention, urgent"),
            OpenApiParameter("paciente", str),
            *DATE_FILTERS,
        ]
    )
)
@extend_schema(tags=["alertas"])
class AlertViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = AlertSerializer

    def get_queryset(self):
        qs = Alert.objects.filter(
            paciente__in=accessible_patients(self.request.user)
        ).select_related("paciente__usuario", "atendida_por")
        if self.action != "list":
            return qs
        params = self.request.query_params
        estado = params.get("estado", "pendiente")
        if estado == "pendiente":
            qs = qs.filter(atendida_en__isnull=True)
        elif estado == "atendida":
            qs = qs.filter(atendida_en__isnull=False)
        if severidad := params.get("severidad"):
            qs = qs.filter(severidad=severidad)
        if paciente := params.get("paciente"):
            qs = qs.filter(paciente_id=paciente)
        return filter_by_dates(qs, params, field="creada_en")

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        alert = self.get_object()
        if alert.leida_en is None:
            alert.leida_en = timezone.now()
            alert.save(update_fields=["leida_en"])
        return Response(self.get_serializer(alert).data)

    @extend_schema(request=AttendSerializer)
    @action(detail=True, methods=["post"], permission_classes=[IsDoctorOrAdmin])
    def attend(self, request, pk=None):
        alert = self.get_object()
        serializer = AttendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        now = timezone.now()
        alert.atendida_en = now
        alert.atendida_por = request.user
        alert.leida_en = alert.leida_en or now
        alert.nota_atencion = serializer.validated_data.get("nota", "")
        alert.save(update_fields=["atendida_en", "atendida_por", "leida_en", "nota_atencion"])
        return Response(self.get_serializer(alert).data)


@extend_schema(tags=["panel"], responses=SummarySerializer)
class SummaryView(APIView):
    """Métricas del día para el panel del doctor o del administrador."""

    permission_classes = [IsDoctorOrAdmin]

    def get(self, request):
        return Response(services.build_summary(accessible_patients(request.user)))
