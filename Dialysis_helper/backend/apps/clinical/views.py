from datetime import timedelta

from django.conf import settings
from django.db.models import Case, Exists, IntegerField, OuterRef, Q, Subquery, Value, When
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
    AlertParams,
    DialysisExchange,
    FluidIntake,
    Prescription,
    Symptom,
    VitalSign,
)
from .serializers import (
    AlertParamsCurrentSerializer,
    AlertParamsSerializer,
    AlertSerializer,
    AlertStateSerializer,
    AttendSerializer,
    DashboardSerializer,
    ExchangeSerializer,
    FluidIntakeSerializer,
    HistoryPointSerializer,
    PatientDetailSerializer,
    PatientListSerializer,
    PrescriptionSerializer,
    RecordsByDaySerializer,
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


def int_param(params, name: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(params.get(name, default))))
    except (TypeError, ValueError) as error:
        raise ValidationError({name: "Debe ser un número entero."}) from error


def annotated_patients(user, days: int = 7):
    """Pacientes visibles con estado, cumplimiento y alertas abiertas (calculados aquí)."""
    consent = Consent.objects.filter(
        paciente=OuterRef("pk"),
        version_texto=settings.CONSENT_VERSION,
        retirado_en__isnull=True,
    )
    latest_exchange = (
        DialysisExchange.objects.filter(paciente=OuterRef("pk"))
        .order_by("-fecha_hora")
        .values("fecha_hora")[:1]
    )
    qs = accessible_patients(user).select_related("prescripcion")
    return services.annotate_clinical_status(qs, days).annotate(
        ultimo_intercambio=Subquery(latest_exchange),
        consentimiento_vigente=Exists(consent),
    )


# --- Pacientes -------------------------------------------------------------------------------


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("q", str, description="Busca por nombre o correo"),
            OpenApiParameter("activo", bool),
            OpenApiParameter("con_alertas", bool, description="Solo con alertas pendientes"),
            OpenApiParameter("estado", str, description="urgente, atencion, estable"),
            OpenApiParameter("sin_registros", bool, description="Sin registros en 48 h"),
            OpenApiParameter("dias", int, description="Período del cumplimiento (1–90, 7)"),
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
        params = self.request.query_params
        days = int_param(params, "dias", 7, 1, 90)
        qs = annotated_patients(self.request.user, days).prefetch_related("cuidadores__cuidador")
        if q := params.get("q"):
            qs = qs.filter(Q(usuario__nombre__icontains=q) | Q(usuario__correo__icontains=q))
        if (activo := params.get("activo")) in ("true", "false"):
            qs = qs.filter(activo=activo == "true")
        if params.get("con_alertas") == "true":
            qs = qs.filter(alertas_pendientes__gt=0)
        if estado := params.get("estado"):
            qs = qs.filter(estado=estado)
        if params.get("sin_registros") == "true":
            qs = qs.filter(ultimo_registro_raw__lt=services.no_records_cutoff())
        order = Case(
            When(estado=services.STATUS_URGENT, then=Value(0)),
            When(estado=services.STATUS_ATTENTION, then=Value(1)),
            default=Value(2),
            output_field=IntegerField(),
        )
        return qs.order_by(order, "-alertas_pendientes", "usuario__nombre")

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


class PatientParamsMixin:
    def get_patient(self):
        return get_object_or_404(
            accessible_patients(self.request.user), pk=self.kwargs["patient_pk"]
        )

    def require_team(self):
        if role_of(self.request.user) not in (DOCTOR, ADMIN):
            raise PermissionDenied("Solo el equipo de salud modifica esta configuración.")


@extend_schema(tags=["pacientes"])
class ThresholdsView(PatientParamsMixin, APIView):
    """Rangos de alerta con los nombres antiguos (app móvil). Guardar crea una versión nueva."""

    def _payload(self, patient):
        current = services.current_params(patient)
        own = {legacy: None for legacy in services.RANGE_FIELDS}
        if current:
            own = {
                legacy: getattr(current, new) for legacy, new in services.LEGACY_TO_PARAM.items()
            }
        return {
            **own,
            "actualizado_en": current.creado_en if current else None,
            "efectivos": services.effective_ranges(patient),
        }

    @extend_schema(responses=ThresholdsSerializer)
    def get(self, request, patient_pk):
        return Response(ThresholdsSerializer(self._payload(self.get_patient())).data)

    @extend_schema(request=ThresholdsSerializer, responses=ThresholdsSerializer)
    def put(self, request, patient_pk):
        self.require_team()
        patient = self.get_patient()
        current = self._payload(patient)
        serializer = ThresholdsSerializer(data=request.data, context={"current": current})
        serializer.is_valid(raise_exception=True)
        changes = {
            services.LEGACY_TO_PARAM[legacy]: value
            for legacy, value in serializer.validated_data.items()
        }
        services.save_new_params(patient, request.user, changes)
        return Response(ThresholdsSerializer(self._payload(patient)).data)

    patch = put


@extend_schema(tags=["pacientes"])
class AlertParamsView(PatientParamsMixin, APIView):
    """Parámetros de alerta vigentes. PUT o PATCH crea una versión nueva (1.0 → 1.1 → …)."""

    def _payload(self, patient):
        current = services.current_params(patient)
        effective = services.effective_params(patient)
        return {
            "vigente": AlertParamsSerializer(current).data if current else None,
            "version": effective.version,
            "efectivos": effective.valores,
            "por_defecto": services.param_defaults(),
        }

    @extend_schema(responses=AlertParamsCurrentSerializer)
    def get(self, request, patient_pk):
        return Response(self._payload(self.get_patient()))

    @extend_schema(request=AlertParamsSerializer, responses=AlertParamsCurrentSerializer)
    def put(self, request, patient_pk):
        self.require_team()
        patient = self.get_patient()
        current = services.current_params(patient)
        context = {"current": AlertParamsSerializer(current).data if current else {}}
        serializer = AlertParamsSerializer(data=request.data, partial=True, context=context)
        serializer.is_valid(raise_exception=True)
        services.save_new_params(patient, request.user, dict(serializer.validated_data))
        return Response(self._payload(patient))

    patch = put


@extend_schema(tags=["pacientes"])
class AlertParamsVersionsView(PatientParamsMixin, generics.ListAPIView):
    """Historial de versiones de los parámetros de alerta, de la más nueva a la más vieja."""

    serializer_class = AlertParamsSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return AlertParams.objects.none()
        return AlertParams.objects.filter(paciente=self.get_patient()).select_related("creado_por")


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
            OpenApiParameter(
                "estado",
                str,
                description=(
                    "pendiente (no atendidas; por defecto), nueva, revisada, atendida, todas"
                ),
            ),
            OpenApiParameter("severidad", str, description="info, attention, urgent"),
            OpenApiParameter("paciente", str),
            OpenApiParameter("orden", str, description="fecha (por defecto) o severidad"),
            *DATE_FILTERS,
        ]
    )
)
@extend_schema(tags=["alertas"])
class AlertViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Alertas. El equipo las mueve entre nueva, revisada y atendida (o las reabre).

    El paciente y su cuidador solo marcan que la leyeron (read/), sin cambiar ese estado.
    """

    serializer_class = AlertSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        qs = Alert.objects.filter(
            paciente__in=accessible_patients(self.request.user)
        ).select_related("paciente__usuario", "atendida_por", "revisada_por")
        if self.action != "list":
            return qs
        params = self.request.query_params
        estado = params.get("estado", "pendiente")
        if estado == "pendiente":
            qs = qs.exclude(estado=Alert.Estado.ATENDIDA)
        elif estado in Alert.Estado.values:
            qs = qs.filter(estado=estado)
        if severidad := params.get("severidad"):
            qs = qs.filter(severidad=severidad)
        if paciente := params.get("paciente"):
            qs = qs.filter(paciente_id=paciente)
        if params.get("orden") == "severidad":
            rank = Case(
                When(severidad=Alert.Severidad.URGENTE, then=Value(0)),
                When(severidad=Alert.Severidad.ATENCION, then=Value(1)),
                default=Value(2),
                output_field=IntegerField(),
            )
            qs = qs.order_by(rank, "-creada_en")
        return filter_by_dates(qs, params, field="creada_en")

    @extend_schema(request=AlertStateSerializer, responses=AlertSerializer)
    def partial_update(self, request, *args, **kwargs):
        """Cambia el estado del equipo: {estado: nueva|revisada|atendida, accion?}."""
        if role_of(request.user) not in (DOCTOR, ADMIN):
            raise PermissionDenied("Solo el equipo de salud cambia el estado de una alerta.")
        serializer = AlertStateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        alert = services.change_alert_state(
            self.get_object(),
            request.user,
            serializer.validated_data["estado"],
            serializer.validated_data.get("accion", ""),
        )
        return Response(self.get_serializer(alert).data)

    def update(self, request, *args, **kwargs):
        if not kwargs.get("partial"):
            raise ValidationError("Usa PATCH con {estado, accion}.")
        return super().update(request, *args, **kwargs)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        """Lectura del paciente o cuidador en la app. No cambia el estado del equipo."""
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
        services.change_alert_state(
            alert, request.user, Alert.Estado.ATENDIDA, serializer.validated_data.get("nota", "")
        )
        return Response(self.get_serializer(alert).data)


@extend_schema(
    tags=["panel"],
    responses=SummarySerializer,
    parameters=[OpenApiParameter("periodo", int, description="1 (hoy), 7 o 30 días")],
)
class SummaryView(APIView):
    """Indicadores del panel del doctor o del administrador para el período elegido."""

    permission_classes = [IsDoctorOrAdmin]

    def get(self, request):
        days = int_param(request.query_params, "periodo", 1, 1, 90)
        return Response(services.build_summary(accessible_patients(request.user), days))


@extend_schema(
    tags=["panel"],
    responses=RecordsByDaySerializer(many=True),
    parameters=[OpenApiParameter("dias", int, description="1–30, por defecto 9")],
)
class RecordsByDayView(APIView):
    """Registros recibidos por día de todos los pacientes visibles (gráfico de cápsulas)."""

    permission_classes = [IsDoctorOrAdmin]

    def get(self, request):
        days = int_param(request.query_params, "dias", 9, 1, 30)
        rows = services.records_by_day(accessible_patients(request.user), days)
        return Response(RecordsByDaySerializer(rows, many=True).data)
