import re
from datetime import date, datetime, timedelta

from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import Doctor, Patient, PatientCaregiver
from apps.accounts.services import current_consent

from .models import (
    Alert,
    AlertParams,
    DialysisExchange,
    FluidIntake,
    Prescription,
    Symptom,
    VitalSign,
)
from .services import PATIENT_STATUS_CHOICES

HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


# --- Pacientes -------------------------------------------------------------------------------


def _age(born: date | None) -> int | None:
    if not born:
        return None
    today = timezone.localdate()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


class PatientListSerializer(serializers.ModelSerializer):
    nombre = serializers.CharField(source="usuario.nombre", read_only=True)
    correo = serializers.CharField(source="usuario.correo", read_only=True)
    telefono = serializers.CharField(source="usuario.telefono", read_only=True)
    edad = serializers.SerializerMethodField()
    doctor_nombre = serializers.CharField(
        source="doctor.usuario.nombre", read_only=True, default=None
    )
    alertas_pendientes = serializers.IntegerField(read_only=True)
    alertas_urgentes = serializers.IntegerField(read_only=True)
    ultimo_intercambio = serializers.DateTimeField(read_only=True)
    consentimiento_vigente = serializers.BooleanField(read_only=True)
    estado = serializers.ChoiceField(
        choices=PATIENT_STATUS_CHOICES, read_only=True, help_text="Calculado en el servidor"
    )
    cumplimiento_pct = serializers.SerializerMethodField()
    ultimo_registro = serializers.SerializerMethodField()
    modalidad = serializers.CharField(source="prescripcion.modalidad", read_only=True, default=None)
    cuidador = serializers.SerializerMethodField()

    def get_cumplimiento_pct(self, obj) -> int | None:
        value = getattr(obj, "cumplimiento", None)
        return None if value is None else min(100, round(value))

    def get_ultimo_registro(self, obj) -> datetime | None:
        from .services import last_record_value

        return last_record_value(getattr(obj, "ultimo_registro_raw", None))

    def get_cuidador(self, obj) -> dict | None:
        link = next((c for c in obj.cuidadores.all() if c.activo), None)
        return {"nombre": link.cuidador.nombre, "relacion": link.relacion} if link else None

    class Meta:
        model = Patient
        fields = [
            "id",
            "nombre",
            "correo",
            "telefono",
            "fecha_nacimiento",
            "edad",
            "activo",
            "doctor_nombre",
            "sexo",
            "fecha_inicio_dialisis",
            "modalidad",
            "cuidador",
            "estado",
            "cumplimiento_pct",
            "ultimo_registro",
            "alertas_pendientes",
            "alertas_urgentes",
            "ultimo_intercambio",
            "consentimiento_vigente",
        ]

    def get_edad(self, obj) -> int | None:
        return _age(obj.fecha_nacimiento)


class CaregiverLinkSerializer(serializers.ModelSerializer):
    nombre = serializers.CharField(source="cuidador.nombre", read_only=True)
    correo = serializers.CharField(source="cuidador.correo", read_only=True)
    telefono = serializers.CharField(source="cuidador.telefono", read_only=True)

    class Meta:
        model = PatientCaregiver
        fields = ["id", "nombre", "correo", "telefono", "relacion", "activo", "fecha_inicio"]


class DoctorRefSerializer(serializers.ModelSerializer):
    nombre = serializers.CharField(source="usuario.nombre", read_only=True)

    class Meta:
        model = Doctor
        fields = ["id", "nombre", "especialidad", "centro"]


class PatientDetailSerializer(PatientListSerializer):
    doctor = DoctorRefSerializer(read_only=True)
    doctor_id = serializers.PrimaryKeyRelatedField(
        source="doctor",
        queryset=Doctor.objects.all(),
        write_only=True,
        required=False,
        allow_null=True,
    )
    cuidadores = CaregiverLinkSerializer(many=True, read_only=True)
    consentimiento = serializers.SerializerMethodField()

    class Meta(PatientListSerializer.Meta):
        fields = [
            *PatientListSerializer.Meta.fields,
            "doctor",
            "doctor_id",
            "cuidadores",
            "consentimiento",
        ]

    def get_consentimiento(self, obj) -> dict | None:
        consent = current_consent(obj)
        if not consent:
            return None
        return {
            "version": consent.version_texto,
            "aceptado_en": consent.aceptado_en,
            "aceptado_por": consent.aceptado_por.nombre,
        }


# --- Registros -------------------------------------------------------------------------------


class RecordSerializer(serializers.ModelSerializer):
    registrado_por_nombre = serializers.CharField(source="registrado_por.nombre", read_only=True)

    common = ["id", "fecha_hora", "registrado_por_nombre", "creado_en"]

    def validate_fecha_hora(self, value):
        if value > timezone.now() + timedelta(minutes=5):
            raise serializers.ValidationError("La fecha no puede estar en el futuro.")
        return value


class ExchangeSerializer(RecordSerializer):
    paciente_nombre = serializers.CharField(source="paciente.usuario.nombre", read_only=True)

    class Meta:
        model = DialysisExchange
        fields = [
            *RecordSerializer.common,
            "paciente",
            "paciente_nombre",
            "concentracion",
            "volumen_infundido_ml",
            "volumen_drenado_ml",
            "balance_ml",
            "aspecto_efluente",
            "notas",
        ]
        read_only_fields = ["paciente", "balance_ml"]


class VitalSignSerializer(RecordSerializer):
    class Meta:
        model = VitalSign
        fields = [
            *RecordSerializer.common,
            "peso_kg",
            "presion_sistolica",
            "presion_diastolica",
            "frecuencia_cardiaca",
            "temperatura_c",
            "glucosa_mg_dl",
            "notas",
        ]

    def validate(self, attrs):
        merged = {**({} if self.instance is None else self.instance.__dict__), **attrs}
        measures = [
            "peso_kg",
            "presion_sistolica",
            "presion_diastolica",
            "frecuencia_cardiaca",
            "temperatura_c",
            "glucosa_mg_dl",
        ]
        if all(merged.get(m) is None for m in measures):
            raise serializers.ValidationError("Registra al menos una medición.")
        sys_, dia = merged.get("presion_sistolica"), merged.get("presion_diastolica")
        if (sys_ is None) != (dia is None):
            raise serializers.ValidationError(
                "La presión se registra con sistólica y diastólica juntas."
            )
        if sys_ is not None and sys_ <= dia:
            raise serializers.ValidationError(
                "La presión sistólica debe ser mayor que la diastólica."
            )
        return attrs


class FluidIntakeSerializer(RecordSerializer):
    class Meta:
        model = FluidIntake
        fields = [*RecordSerializer.common, "tipo", "cantidad_ml", "descripcion"]


class SymptomSerializer(RecordSerializer):
    tipo_display = serializers.CharField(source="get_tipo_display", read_only=True)

    class Meta:
        model = Symptom
        fields = [*RecordSerializer.common, "tipo", "tipo_display", "intensidad", "notas"]


# --- Configuración clínica -------------------------------------------------------------------


class PrescriptionSerializer(serializers.ModelSerializer):
    actualizada_por_nombre = serializers.CharField(source="actualizada_por.nombre", read_only=True)

    class Meta:
        model = Prescription
        fields = [
            "id",
            "modalidad",
            "intercambios_por_dia",
            "horarios",
            "volumen_ml",
            "concentracion",
            "limite_liquidos_ml",
            "notas",
            "actualizada_por_nombre",
            "actualizada_en",
        ]

    def validate_horarios(self, value):
        if not isinstance(value, list) or not all(
            isinstance(h, str) and HHMM.match(h) for h in value
        ):
            raise serializers.ValidationError('Usa una lista de horas "HH:MM".')
        return sorted(set(value))

    def validate(self, attrs):
        count = attrs.get("intercambios_por_dia", getattr(self.instance, "intercambios_por_dia", 4))
        hours = attrs.get("horarios", getattr(self.instance, "horarios", []))
        if hours and len(hours) != count:
            raise serializers.ValidationError(
                {"horarios": f"Indica {count} horarios, uno por intercambio."}
            )
        return attrs


def _decimal(digits, places):
    return serializers.DecimalField(
        max_digits=digits, decimal_places=places, allow_null=True, required=False
    )


def _integer(minimum=0):
    return serializers.IntegerField(min_value=minimum, allow_null=True, required=False)


class ThresholdsSerializer(serializers.Serializer):
    """Fachada del endpoint antiguo thresholds/ (app móvil) sobre AlertParams."""

    peso_min_kg = _decimal(5, 2)
    peso_max_kg = _decimal(5, 2)
    sistolica_min = _integer()
    sistolica_max = _integer()
    diastolica_min = _integer()
    diastolica_max = _integer()
    temperatura_max_c = _decimal(4, 1)
    glucosa_min = _integer()
    glucosa_max = _integer()
    balance_min_ml = _integer(minimum=None)
    actualizado_en = serializers.DateTimeField(read_only=True, allow_null=True)
    efectivos = serializers.DictField(read_only=True)

    def validate(self, attrs):
        return check_pairs(attrs, self.context.get("current"), LEGACY_PAIRS)


LEGACY_PAIRS = [
    ("peso_min_kg", "peso_max_kg"),
    ("sistolica_min", "sistolica_max"),
    ("diastolica_min", "diastolica_max"),
    ("glucosa_min", "glucosa_max"),
]
PARAM_PAIRS = [
    ("peso_min_kg", "peso_max_kg"),
    ("presion_alta_min", "presion_alta_max"),
    ("presion_baja_min", "presion_baja_max"),
    ("glucosa_min", "glucosa_max"),
]


def check_pairs(attrs, current: dict | None, pairs):
    """Cada mínimo debe ser menor que su máximo (con los valores nuevos o los vigentes)."""
    current = current or {}
    for low, high in pairs:
        lo = attrs[low] if low in attrs else current.get(low)
        hi = attrs[high] if high in attrs else current.get(high)
        if lo is not None and hi is not None and lo >= hi:
            raise serializers.ValidationError({low: "El mínimo debe ser menor que el máximo."})
    return attrs


class AlertParamsSerializer(serializers.ModelSerializer):
    """Parámetros de alerta. PUT/PATCH crea una versión nueva; nunca edita una anterior."""

    version = serializers.CharField(read_only=True)
    creado_por_nombre = serializers.CharField(source="creado_por.nombre", read_only=True)

    class Meta:
        model = AlertParams
        fields = [
            "id",
            "version",
            "presion_alta_max",
            "presion_alta_min",
            "presion_baja_max",
            "presion_baja_min",
            "temperatura_max_c",
            "ganancia_peso_48h_kg",
            "peso_min_kg",
            "peso_max_kg",
            "glucosa_min",
            "glucosa_max",
            "balance_min_ml",
            "liquidos_activo",
            "limite_liquidos_ml",
            "horarios_recordatorio",
            "alertas_activas",
            "creado_por_nombre",
            "creado_en",
        ]
        read_only_fields = ["id", "creado_en"]

    def validate_horarios_recordatorio(self, value):
        if not isinstance(value, list) or not all(
            isinstance(h, str) and HHMM.match(h) for h in value
        ):
            raise serializers.ValidationError("Usa horas HH:MM, por ejemplo 08:00.")
        return sorted(set(value))

    def validate_alertas_activas(self, value):
        allowed = {"intercambios", "medicamentos", "pendiente", "rango", "urgente"}
        if not isinstance(value, dict) or not set(value) <= allowed:
            raise serializers.ValidationError(f"Claves permitidas: {', '.join(sorted(allowed))}.")
        if not all(isinstance(v, bool) for v in value.values()):
            raise serializers.ValidationError("Los valores son verdadero o falso.")
        return value

    def validate(self, attrs):
        return check_pairs(attrs, self.context.get("current"), PARAM_PAIRS)


class AlertParamsCurrentSerializer(serializers.Serializer):
    """Respuesta de GET alert-params/: la versión vigente y los valores que se aplican."""

    vigente = AlertParamsSerializer(allow_null=True)
    version = serializers.CharField(help_text="'base' si aún no tiene parámetros propios")
    efectivos = serializers.DictField()
    por_defecto = serializers.DictField(help_text="Valores de EJEMPLO, no criterios clínicos")


# --- Alertas ---------------------------------------------------------------------------------


class AlertSerializer(serializers.ModelSerializer):
    paciente_nombre = serializers.CharField(source="paciente.usuario.nombre", read_only=True)
    atendida_por_nombre = serializers.CharField(
        source="atendida_por.nombre", read_only=True, default=None
    )
    severidad_display = serializers.CharField(source="get_severidad_display", read_only=True)
    revisada_por_nombre = serializers.CharField(
        source="revisada_por.nombre", read_only=True, default=None
    )
    accion_tomada = serializers.CharField(source="nota_atencion", read_only=True)
    leida_por_paciente = serializers.SerializerMethodField()
    regla_display = serializers.SerializerMethodField()

    class Meta:
        model = Alert
        fields = [
            "id",
            "paciente",
            "paciente_nombre",
            "severidad",
            "severidad_display",
            "categoria",
            "mensaje",
            "origen_tipo",
            "origen_id",
            "regla",
            "regla_display",
            "version_regla",
            "repeticiones",
            "ultima_repeticion_en",
            "estado",
            "leida_en",
            "leida_por_paciente",
            "revisada_por_nombre",
            "revisada_en",
            "atendida_por_nombre",
            "atendida_en",
            "accion_tomada",
            "nota_atencion",
            "creada_en",
        ]
        read_only_fields = fields

    def get_leida_por_paciente(self, obj) -> bool:
        return obj.leida_en is not None

    def get_regla_display(self, obj) -> str:
        from .services import RULE_LABELS

        label = RULE_LABELS.get(obj.regla, obj.get_categoria_display())
        if obj.version_regla and obj.version_regla != "base":
            return f"{label} · regla v{obj.version_regla}"
        return f"{label} · valores por defecto"


class AlertStateSerializer(serializers.Serializer):
    estado = serializers.ChoiceField(choices=Alert.Estado.choices)
    accion = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class AttendSerializer(serializers.Serializer):
    nota = serializers.CharField(required=False, allow_blank=True, max_length=2000)


# --- Agregados (solo documentación del esquema) ----------------------------------------------


class _Alertas(serializers.Serializer):
    total = serializers.IntegerField()
    urgent = serializers.IntegerField()
    attention = serializers.IntegerField()
    info = serializers.IntegerField()


class _EstadoPacientes(serializers.Serializer):
    estable = serializers.IntegerField()
    atencion = serializers.IntegerField()
    urgente = serializers.IntegerField()


class SummarySerializer(serializers.Serializer):
    periodo_dias = serializers.IntegerField()
    pacientes_con_plan = serializers.IntegerField()
    sin_registros_48h = serializers.IntegerField()
    cumplimiento_promedio_pct = serializers.IntegerField(allow_null=True)
    cumplimiento_anterior_pct = serializers.IntegerField(allow_null=True)
    estado_pacientes = _EstadoPacientes()
    alertas_urgentes_abiertas = serializers.IntegerField()
    alertas_por_atender = _Alertas()
    pacientes_activos = serializers.IntegerField()
    intercambios_hoy = serializers.IntegerField()
    intercambios_esperados_hoy = serializers.IntegerField()
    adherencia_hoy_pct = serializers.IntegerField(allow_null=True)
    pacientes_sin_registro_hoy = serializers.IntegerField()
    alertas_pendientes = _Alertas()


class HistoryPointSerializer(serializers.Serializer):
    fecha = serializers.DateField()
    peso_kg = serializers.DecimalField(max_digits=5, decimal_places=2, allow_null=True)
    sistolica = serializers.IntegerField(allow_null=True)
    diastolica = serializers.IntegerField(allow_null=True)
    balance_ml = serializers.IntegerField()
    intercambios = serializers.IntegerField()
    liquidos_ml = serializers.IntegerField()


class DashboardSerializer(serializers.Serializer):
    paciente = serializers.DictField()
    fecha = serializers.DateField()
    intercambios = serializers.DictField()
    peso = serializers.DictField()
    peso_semana = serializers.ListField(child=serializers.DictField())
    presion = serializers.DictField(allow_null=True)
    temperatura_c = serializers.DecimalField(max_digits=4, decimal_places=1, allow_null=True)
    balance_ml = serializers.IntegerField()
    liquidos = serializers.DictField()
    pendiente = serializers.CharField(allow_null=True)
    alertas = serializers.ListField(child=serializers.DictField())
    consentimiento_vigente = serializers.BooleanField()


class RecordsByDaySerializer(serializers.Serializer):
    fecha = serializers.DateField()
    registros = serializers.IntegerField()
