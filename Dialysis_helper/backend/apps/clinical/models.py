"""Registros clínicos del cuidado domiciliario de diálisis peritoneal.

Todos los registros pertenecen a un paciente (accounts.Patient) y guardan quién los cargó.
"""

import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.accounts.models import Patient


class Concentracion(models.TextChoices):
    GLUCOSA_1_5 = "1.5", "Glucosa 1.5 %"
    GLUCOSA_2_5 = "2.5", "Glucosa 2.5 %"
    GLUCOSA_4_25 = "4.25", "Glucosa 4.25 %"
    ICODEXTRINA = "icodextrina", "Icodextrina 7.5 %"


class ClinicalRecord(models.Model):
    """Campos comunes de los registros que cargan paciente y cuidador."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    fecha_hora = models.DateTimeField(db_index=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ["-fecha_hora"]


class DialysisExchange(ClinicalRecord):
    """Un intercambio de diálisis peritoneal (infusión, permanencia y drenaje)."""

    class Aspecto(models.TextChoices):
        CLARO = "claro", "Claro"
        TURBIO = "turbio", "Turbio"
        SANGUINOLENTO = "sanguinolento", "Con sangre"
        FIBRINA = "fibrina", "Con fibrina"

    paciente = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="intercambios")
    concentracion = models.CharField(max_length=12, choices=Concentracion.choices)
    volumen_infundido_ml = models.PositiveIntegerField(
        validators=[MinValueValidator(100), MaxValueValidator(5000)]
    )
    volumen_drenado_ml = models.PositiveIntegerField(validators=[MaxValueValidator(6000)])
    # Ultrafiltración del intercambio: drenado − infundido (positivo = líquido retirado).
    balance_ml = models.IntegerField(editable=False)
    aspecto_efluente = models.CharField(
        max_length=15, choices=Aspecto.choices, default=Aspecto.CLARO
    )
    notas = models.TextField(blank=True)

    class Meta(ClinicalRecord.Meta):
        db_table = "clinical_exchange"
        verbose_name = "Intercambio"
        verbose_name_plural = "Intercambios"

    def __str__(self):
        return f"Intercambio {self.paciente} {self.fecha_hora:%Y-%m-%d %H:%M}"

    def save(self, *args, **kwargs):
        self.balance_ml = self.volumen_drenado_ml - self.volumen_infundido_ml
        super().save(*args, **kwargs)


class VitalSign(ClinicalRecord):
    paciente = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="signos_vitales")
    peso_kg = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(20), MaxValueValidator(300)],
    )
    presion_sistolica = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(50), MaxValueValidator(260)]
    )
    presion_diastolica = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(30), MaxValueValidator(160)]
    )
    frecuencia_cardiaca = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(30), MaxValueValidator(220)]
    )
    temperatura_c = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
        validators=[MinValueValidator(33), MaxValueValidator(43)],
    )
    glucosa_mg_dl = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(20), MaxValueValidator(700)]
    )
    notas = models.TextField(blank=True)

    class Meta(ClinicalRecord.Meta):
        db_table = "clinical_vital_sign"
        verbose_name = "Signos vitales"
        verbose_name_plural = "Signos vitales"

    def __str__(self):
        return f"Signos vitales {self.paciente} {self.fecha_hora:%Y-%m-%d %H:%M}"


class FluidIntake(ClinicalRecord):
    class Tipo(models.TextChoices):
        AGUA = "agua", "Agua"
        BEBIDA = "bebida", "Otra bebida"
        ALIMENTO = "alimento", "Alimento con líquido"
        OTRO = "otro", "Otro"

    paciente = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="liquidos")
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.AGUA)
    cantidad_ml = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5000)]
    )
    descripcion = models.CharField(max_length=200, blank=True)

    class Meta(ClinicalRecord.Meta):
        db_table = "clinical_fluid_intake"
        verbose_name = "Ingesta de líquidos"
        verbose_name_plural = "Ingestas de líquidos"

    def __str__(self):
        return f"Líquidos {self.paciente} {self.cantidad_ml} ml"


class Symptom(ClinicalRecord):
    class Tipo(models.TextChoices):
        DOLOR_ABDOMINAL = "dolor_abdominal", "Dolor abdominal"
        FIEBRE = "fiebre", "Fiebre o escalofríos"
        NAUSEAS = "nauseas", "Náuseas o vómitos"
        EDEMA = "edema", "Hinchazón (edema)"
        DISNEA = "disnea", "Falta de aire"
        MAREO = "mareo", "Mareo"
        CALAMBRES = "calambres", "Calambres"
        ORIFICIO = "orificio_salida", "Problema en el orificio del catéter"
        OTRO = "otro", "Otro"

    paciente = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="sintomas")
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    intensidad = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(10)]
    )
    notas = models.TextField(blank=True)

    class Meta(ClinicalRecord.Meta):
        db_table = "clinical_symptom"
        verbose_name = "Síntoma"
        verbose_name_plural = "Síntomas"

    def __str__(self):
        return f"{self.get_tipo_display()} ({self.intensidad}/10) {self.paciente}"


class Prescription(models.Model):
    """Pauta de diálisis que define el doctor. Una vigente por paciente."""

    class Modalidad(models.TextChoices):
        DPCA = "DPCA", "Diálisis peritoneal continua ambulatoria"
        DPA = "DPA", "Diálisis peritoneal automatizada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    paciente = models.OneToOneField(Patient, on_delete=models.CASCADE, related_name="prescripcion")
    modalidad = models.CharField(max_length=4, choices=Modalidad.choices, default=Modalidad.DPCA)
    intercambios_por_dia = models.PositiveSmallIntegerField(
        default=4, validators=[MinValueValidator(1), MaxValueValidator(8)]
    )
    # Horas del día en formato "HH:MM", una por intercambio.
    horarios = models.JSONField(default=list)
    volumen_ml = models.PositiveIntegerField(
        default=2000, validators=[MinValueValidator(100), MaxValueValidator(5000)]
    )
    concentracion = models.CharField(
        max_length=12, choices=Concentracion.choices, default=Concentracion.GLUCOSA_1_5
    )
    limite_liquidos_ml = models.PositiveIntegerField(
        default=1000, validators=[MinValueValidator(100), MaxValueValidator(5000)]
    )
    notas = models.TextField(blank=True)
    actualizada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    actualizada_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "clinical_prescription"
        verbose_name = "Prescripción"
        verbose_name_plural = "Prescripciones"

    def __str__(self):
        return f"Prescripción de {self.paciente}"


class ClinicalThresholds(models.Model):
    """OBSOLETO: reemplazado por AlertParams (versionado). Sus datos se copiaron a AlertParams
    v1.0 en la migración 0003. Se conserva solo hasta confirmar que nada más lo usa."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    paciente = models.OneToOneField(Patient, on_delete=models.CASCADE, related_name="rangos")
    peso_min_kg = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    peso_max_kg = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    sistolica_min = models.PositiveSmallIntegerField(null=True, blank=True)
    sistolica_max = models.PositiveSmallIntegerField(null=True, blank=True)
    diastolica_min = models.PositiveSmallIntegerField(null=True, blank=True)
    diastolica_max = models.PositiveSmallIntegerField(null=True, blank=True)
    temperatura_max_c = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    glucosa_min = models.PositiveSmallIntegerField(null=True, blank=True)
    glucosa_max = models.PositiveSmallIntegerField(null=True, blank=True)
    balance_min_ml = models.IntegerField(null=True, blank=True)
    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "clinical_thresholds"
        verbose_name = "Rangos de alerta"
        verbose_name_plural = "Rangos de alerta"

    def __str__(self):
        return f"Rangos de {self.paciente}"


def default_active_alerts() -> dict:
    keys = ("intercambios", "medicamentos", "pendiente", "rango", "urgente")
    return dict.fromkeys(keys, True)


class AlertParams(models.Model):
    """Parámetros de alerta del paciente. Cada guardado crea una versión nueva (1.0, 1.1, …).

    Los umbrales vacíos usan el valor por defecto del sistema (CLINICAL_DEFAULT_RANGES), que es
    de EJEMPLO y no un criterio clínico. Cada alerta guarda la versión con la que se generó.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    paciente = models.ForeignKey(
        Patient, on_delete=models.CASCADE, related_name="parametros_alerta"
    )
    version_mayor = models.PositiveSmallIntegerField(default=1)
    version_menor = models.PositiveSmallIntegerField(default=0)

    # Presión: "alta" = sistólica, "baja" = diastólica (términos de la interfaz).
    presion_alta_max = models.PositiveSmallIntegerField(null=True, blank=True)
    presion_alta_min = models.PositiveSmallIntegerField(null=True, blank=True)
    presion_baja_max = models.PositiveSmallIntegerField(null=True, blank=True)
    presion_baja_min = models.PositiveSmallIntegerField(null=True, blank=True)
    temperatura_max_c = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    ganancia_peso_48h_kg = models.DecimalField(
        max_digits=3, decimal_places=1, null=True, blank=True
    )
    peso_min_kg = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    peso_max_kg = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    glucosa_min = models.PositiveSmallIntegerField(null=True, blank=True)
    glucosa_max = models.PositiveSmallIntegerField(null=True, blank=True)
    balance_min_ml = models.IntegerField(null=True, blank=True)

    # Líquidos: apagado por defecto. Sin límite propio se usa el de la prescripción.
    liquidos_activo = models.BooleanField(default=False)
    limite_liquidos_ml = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(100), MaxValueValidator(5000)]
    )
    horarios_recordatorio = models.JSONField(default=list, blank=True)
    alertas_activas = models.JSONField(default=default_active_alerts)

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "clinical_alert_params"
        verbose_name = "Parámetros de alerta"
        verbose_name_plural = "Parámetros de alerta"
        ordering = ["-version_mayor", "-version_menor"]
        constraints = [
            models.UniqueConstraint(
                fields=["paciente", "version_mayor", "version_menor"],
                name="alert_params_version_unica",
            )
        ]

    def __str__(self):
        return f"Parámetros v{self.version} de {self.paciente}"

    @property
    def version(self) -> str:
        return f"{self.version_mayor}.{self.version_menor}"


class Alert(models.Model):
    class Estado(models.TextChoices):
        """Flujo del equipo de salud. La lectura del paciente se guarda aparte (leida_en)."""

        NUEVA = "nueva", "Nueva"
        REVISADA = "revisada", "Revisada"
        ATENDIDA = "atendida", "Atendida"

    class Severidad(models.TextChoices):
        INFO = "info", "Informativa"
        ATENCION = "attention", "Atención"
        URGENTE = "urgent", "Urgente"

    class Categoria(models.TextChoices):
        SIGNOS = "signos_vitales", "Signos vitales"
        INTERCAMBIO = "intercambio", "Intercambio"
        SINTOMA = "sintoma", "Síntoma"
        LIQUIDOS = "liquidos", "Líquidos"
        ADHERENCIA = "adherencia", "Adherencia"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    paciente = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="alertas")
    severidad = models.CharField(max_length=10, choices=Severidad.choices)
    categoria = models.CharField(max_length=20, choices=Categoria.choices)
    mensaje = models.CharField(max_length=300)
    origen_tipo = models.CharField(max_length=30, blank=True)
    origen_id = models.UUIDField(null=True, blank=True)
    regla = models.CharField(max_length=40, blank=True)
    version_regla = models.CharField(
        max_length=10, blank=True, help_text="Versión de AlertParams ('base' = por defecto)"
    )
    estado = models.CharField(
        max_length=10, choices=Estado.choices, default=Estado.NUEVA, db_index=True
    )
    repeticiones = models.PositiveSmallIntegerField(default=1)
    ultima_repeticion_en = models.DateTimeField(null=True, blank=True)
    # Lectura del paciente o cuidador en la app. No cambia el estado del equipo.
    leida_en = models.DateTimeField(null=True, blank=True)
    revisada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="alertas_revisadas",
    )
    revisada_en = models.DateTimeField(null=True, blank=True)
    atendida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="alertas_atendidas",
    )
    atendida_en = models.DateTimeField(null=True, blank=True)
    nota_atencion = models.TextField(blank=True, help_text="Acción tomada")
    creada_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "clinical_alert"
        verbose_name = "Alerta"
        verbose_name_plural = "Alertas"
        ordering = ["-creada_en"]

    def __str__(self):
        return f"[{self.severidad}] {self.mensaje}"
