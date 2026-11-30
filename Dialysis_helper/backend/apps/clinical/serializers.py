import re
from datetime import date, timedelta

from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import Doctor, Patient, PatientCaregiver
from apps.accounts.services import current_consent

from .models import (
    Alert,
    ClinicalThresholds,
    DialysisExchange,
    FluidIntake,
    Prescription,
    Symptom,
    VitalSign,
)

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


class ThresholdsSerializer(serializers.ModelSerializer):
    efectivos = serializers.SerializerMethodField()

    class Meta:
        model = ClinicalThresholds
        fields = [
            "peso_min_kg",
            "peso_max_kg",
            "sistolica_min",
            "sistolica_max",
            "diastolica_min",
            "diastolica_max",
            "temperatura_max_c",
            "glucosa_min",
            "glucosa_max",
            "balance_min_ml",
            "actualizado_en",
            "efectivos",
        ]
        read_only_fields = ["actualizado_en"]

    def get_efectivos(self, obj) -> dict:
        from .services import effective_ranges

        return effective_ranges(obj.paciente)

    def validate(self, attrs):
        for low, high in [
            ("peso_min_kg", "peso_max_kg"),
            ("sistolica_min", "sistolica_max"),
            ("diastolica_min", "diastolica_max"),
            ("glucosa_min", "glucosa_max"),
        ]:
            lo = attrs.get(low, getattr(self.instance, low, None))
            hi = attrs.get(high, getattr(self.instance, high, None))
            if lo is not None and hi is not None and lo >= hi:
                raise serializers.ValidationError({low: "El mínimo debe ser menor que el máximo."})
        return attrs


# --- Alertas ---------------------------------------------------------------------------------


class AlertSerializer(serializers.ModelSerializer):
    paciente_nombre = serializers.CharField(source="paciente.usuario.nombre", read_only=True)
    atendida_por_nombre = serializers.CharField(
        source="atendida_por.nombre", read_only=True, default=None
    )
    severidad_display = serializers.CharField(source="get_severidad_display", read_only=True)
    estado = serializers.SerializerMethodField()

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
            "estado",
            "leida_en",
            "atendida_por_nombre",
            "atendida_en",
            "nota_atencion",
            "creada_en",
        ]
        read_only_fields = fields

    def get_estado(self, obj) -> str:
        if obj.atendida_en:
            return "atendida"
        return "leida" if obj.leida_en else "nueva"


class AttendSerializer(serializers.Serializer):
    nota = serializers.CharField(required=False, allow_blank=True, max_length=2000)


# --- Agregados (solo documentación del esquema) ----------------------------------------------


class _Alertas(serializers.Serializer):
    total = serializers.IntegerField()
    urgent = serializers.IntegerField()
    attention = serializers.IntegerField()
    info = serializers.IntegerField()


class SummarySerializer(serializers.Serializer):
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
