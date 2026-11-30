"""Reglas de alertas, estado del paciente y agregados del seguimiento clínico.

IMPORTANTE: los umbrales por defecto (settings.CLINICAL_DEFAULT_RANGES) son de EJEMPLO para el
prototipo. No son criterios clínicos: el equipo de salud define los de cada paciente en
AlertParams (versionados) y esos valores tienen prioridad.

Los textos de las alertas describen el dato registrado. No interpretan ni diagnostican.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import (
    Case,
    CharField,
    Count,
    F,
    FloatField,
    IntegerField,
    Max,
    Min,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Cast, Coalesce, Greatest, Least, TruncDate
from django.utils import timezone

from apps.accounts.models import Patient
from apps.accounts.services import has_current_consent

from .models import (
    Alert,
    AlertParams,
    DialysisExchange,
    FluidIntake,
    Symptom,
    VitalSign,
    default_active_alerts,
)

# Nombres antiguos (endpoint thresholds/, usado por la app móvil) → campos de AlertParams.
LEGACY_TO_PARAM = {
    "peso_min_kg": "peso_min_kg",
    "peso_max_kg": "peso_max_kg",
    "sistolica_min": "presion_alta_min",
    "sistolica_max": "presion_alta_max",
    "diastolica_min": "presion_baja_min",
    "diastolica_max": "presion_baja_max",
    "temperatura_max_c": "temperatura_max_c",
    "glucosa_min": "glucosa_min",
    "glucosa_max": "glucosa_max",
    "balance_min_ml": "balance_min_ml",
}
RANGE_FIELDS = tuple(LEGACY_TO_PARAM)
THRESHOLD_FIELDS = (*LEGACY_TO_PARAM.values(), "ganancia_peso_48h_kg")
CONFIG_FIELDS = (
    "liquidos_activo",
    "limite_liquidos_ml",
    "horarios_recordatorio",
    "alertas_activas",
)
BASE_VERSION = "base"

RULE_LABELS = {
    "efluente_turbio": "Efluente turbio",
    "efluente_sangre": "Efluente con sangre",
    "efluente_fibrina": "Efluente con fibrina",
    "balance_bajo": "Balance por debajo del mínimo",
    "peso_fuera_rango": "Peso fuera de rango",
    "ganancia_peso": "Ganancia de peso",
    "presion_fuera_rango": "Valor fuera de rango",
    "temperatura_alta": "Temperatura sobre el máximo",
    "glucosa_fuera_rango": "Glucosa fuera de rango",
    "sintoma_alarma": "Síntoma de alarma",
    "sintoma": "Síntoma intenso",
    "limite_liquidos": "Límite de líquidos",
    "sin_registros": "Paciente sin registros",
    "frase_alarma": "Frase de alarma en un mensaje",
}


def fmt_num(value, decimals: int = 0) -> str:
    """Número con coma decimal (es-DO), como lo ve la persona usuaria."""
    return f"{Decimal(str(value)):.{decimals}f}".replace(".", ",")


# --- Parámetros de alerta --------------------------------------------------------------------


def param_defaults() -> dict:
    ranges = settings.CLINICAL_DEFAULT_RANGES
    values = {new: ranges.get(legacy) for legacy, new in LEGACY_TO_PARAM.items()}
    values["ganancia_peso_48h_kg"] = ranges.get("ganancia_peso_48h_kg")
    return values


def current_params(patient: Patient) -> AlertParams | None:
    return AlertParams.objects.filter(paciente=patient).first()


@dataclass
class EffectiveParams:
    """Umbrales que se aplican hoy: los del paciente y, donde falten, los por defecto."""

    version: str
    valores: dict
    liquidos_activo: bool = False
    limite_liquidos_ml: int | None = None
    horarios_recordatorio: list = field(default_factory=list)
    alertas_activas: dict = field(default_factory=default_active_alerts)

    def active(self, key: str) -> bool:
        return bool(self.alertas_activas.get(key, True))


def effective_params(patient: Patient) -> EffectiveParams:
    params = current_params(patient)
    values = param_defaults()
    if params is None:
        return EffectiveParams(version=BASE_VERSION, valores=values)
    for name in THRESHOLD_FIELDS:
        if (value := getattr(params, name)) is not None:
            values[name] = value
    return EffectiveParams(
        version=params.version,
        valores=values,
        liquidos_activo=params.liquidos_activo,
        limite_liquidos_ml=params.limite_liquidos_ml,
        horarios_recordatorio=list(params.horarios_recordatorio),
        alertas_activas={**default_active_alerts(), **(params.alertas_activas or {})},
    )


def effective_ranges(patient: Patient) -> dict:
    """Rangos efectivos con los nombres antiguos (respuesta de thresholds/)."""
    values = effective_params(patient).valores
    return {legacy: values[new] for legacy, new in LEGACY_TO_PARAM.items()}


@transaction.atomic
def save_new_params(patient: Patient, author, changes: dict) -> AlertParams:
    """Guarda una versión nueva (1.0, 1.1, …) a partir de la vigente más los cambios."""
    previous = (
        AlertParams.objects.select_for_update().filter(paciente=patient).first()
        if AlertParams.objects.filter(paciente=patient).exists()
        else None
    )
    data = {}
    for name in (*THRESHOLD_FIELDS, *CONFIG_FIELDS):
        data[name] = getattr(previous, name) if previous else None
    if previous is None:
        data.update(
            liquidos_activo=False, horarios_recordatorio=[], alertas_activas=default_active_alerts()
        )
    data.update(changes)
    if "alertas_activas" in changes:
        data["alertas_activas"] = {**default_active_alerts(), **(changes["alertas_activas"] or {})}
    major, minor = (previous.version_mayor, previous.version_menor + 1) if previous else (1, 0)
    return AlertParams.objects.create(
        paciente=patient, version_mayor=major, version_menor=minor, creado_por=author, **data
    )


# --- Creación de alertas ---------------------------------------------------------------------


def _outside(value, low, high) -> bool:
    if value is None:
        return False
    value = Decimal(str(value))
    return (low is not None and value < Decimal(str(low))) or (
        high is not None and value > Decimal(str(high))
    )


def create_alert(
    *, patient, severidad, categoria, regla, mensaje, version, origen=None, now=None
) -> Alert:
    """Crea la alerta o, si la misma regla ya alertó el máximo del día, suma una repetición.

    Las urgentes nunca se agrupan: cada una se ve por separado.
    """
    now = now or timezone.now()
    if severidad != Alert.Severidad.URGENTE:
        start, end = day_bounds(timezone.localtime(now).date())
        same_day = Alert.objects.filter(
            paciente=patient, regla=regla, creada_en__range=(start, end)
        )
        if same_day.count() >= settings.ALERT_REPEAT_LIMIT_PER_DAY:
            last = same_day.order_by("-creada_en").first()
            Alert.objects.filter(pk=last.pk).update(
                repeticiones=F("repeticiones") + 1, ultima_repeticion_en=now
            )
            last.refresh_from_db()
            return last
    return Alert.objects.create(
        paciente=patient,
        severidad=severidad,
        categoria=categoria,
        regla=regla,
        version_regla=version,
        mensaje=mensaje,
        origen_tipo=origen._meta.model_name if origen is not None else "",
        origen_id=origen.pk if origen is not None else None,
    )


def _alert(record, params: EffectiveParams, severidad, categoria, regla, mensaje) -> Alert:
    return create_alert(
        patient=record.paciente,
        severidad=severidad,
        categoria=categoria,
        regla=regla,
        mensaje=mensaje,
        version=params.version,
        origen=record,
    )


# --- Reglas ----------------------------------------------------------------------------------


def evaluate_vital(vital: VitalSign) -> list[Alert]:
    p = effective_params(vital.paciente)
    v = p.valores
    S, C = Alert.Severidad, Alert.Categoria
    alerts = []
    if not p.active("rango"):
        return alerts

    if _outside(vital.peso_kg, v["peso_min_kg"], v["peso_max_kg"]):
        alerts.append(
            _alert(
                vital,
                p,
                S.ATENCION,
                C.SIGNOS,
                "peso_fuera_rango",
                f"Peso de {fmt_num(vital.peso_kg, 1)} kg fuera del rango indicado.",
            )
        )
    if vital.peso_kg is not None and v["ganancia_peso_48h_kg"] is not None:
        lowest = (
            VitalSign.objects.filter(
                paciente=vital.paciente,
                peso_kg__isnull=False,
                fecha_hora__gte=vital.fecha_hora - timedelta(hours=48),
                fecha_hora__lt=vital.fecha_hora,
            )
            .exclude(pk=vital.pk)
            .aggregate(m=Min("peso_kg"))["m"]
        )
        if lowest is not None:
            gain = Decimal(str(vital.peso_kg)) - Decimal(str(lowest))
            if gain > Decimal(str(v["ganancia_peso_48h_kg"])):
                alerts.append(
                    _alert(
                        vital,
                        p,
                        S.ATENCION,
                        C.SIGNOS,
                        "ganancia_peso",
                        f"Ganancia de peso de {fmt_num(gain, 1)} kg en 48 h.",
                    )
                )
    if _outside(vital.presion_sistolica, v["presion_alta_min"], v["presion_alta_max"]) or _outside(
        vital.presion_diastolica, v["presion_baja_min"], v["presion_baja_max"]
    ):
        severe = (vital.presion_sistolica or 0) >= 180 or (vital.presion_diastolica or 0) >= 110
        alerts.append(
            _alert(
                vital,
                p,
                S.URGENTE if severe else S.ATENCION,
                C.SIGNOS,
                "presion_fuera_rango",
                f"Presión de {vital.presion_sistolica}/{vital.presion_diastolica} mmHg "
                f"fuera del rango indicado.",
            )
        )
    if _outside(vital.temperatura_c, None, v["temperatura_max_c"]):
        alerts.append(
            _alert(
                vital,
                p,
                S.URGENTE,
                C.SIGNOS,
                "temperatura_alta",
                f"Temperatura de {fmt_num(vital.temperatura_c, 1)} °C, por encima de "
                f"{fmt_num(v['temperatura_max_c'], 1)} °C.",
            )
        )
    if _outside(vital.glucosa_mg_dl, v["glucosa_min"], v["glucosa_max"]):
        alerts.append(
            _alert(
                vital,
                p,
                S.ATENCION,
                C.SIGNOS,
                "glucosa_fuera_rango",
                f"Glucosa de {vital.glucosa_mg_dl} mg/dL fuera del rango indicado.",
            )
        )
    return alerts


def evaluate_exchange(exchange: DialysisExchange) -> list[Alert]:
    """El aspecto del efluente siempre alerta (no se puede apagar)."""
    p = effective_params(exchange.paciente)
    S, C, A = Alert.Severidad, Alert.Categoria, DialysisExchange.Aspecto
    alerts = []
    aspect_rules = {
        A.TURBIO: (S.URGENTE, "efluente_turbio", "Líquido drenado turbio."),
        A.SANGUINOLENTO: (S.ATENCION, "efluente_sangre", "Líquido drenado con sangre."),
        A.FIBRINA: (S.INFO, "efluente_fibrina", "Líquido drenado con fibrina."),
    }
    if exchange.aspecto_efluente in aspect_rules:
        severidad, regla, mensaje = aspect_rules[exchange.aspecto_efluente]
        alerts.append(_alert(exchange, p, severidad, C.INTERCAMBIO, regla, mensaje))

    balance_min = p.valores["balance_min_ml"]
    if p.active("rango") and balance_min is not None and exchange.balance_ml < balance_min:
        alerts.append(
            _alert(
                exchange,
                p,
                S.ATENCION,
                C.INTERCAMBIO,
                "balance_bajo",
                f"Balance del intercambio de {exchange.balance_ml} ml.",
            )
        )
    return alerts


def evaluate_symptom(symptom: Symptom) -> list[Alert]:
    p = effective_params(symptom.paciente)
    if not p.active("urgente"):
        return []
    S, T = Alert.Severidad, Symptom.Tipo
    urgent_types = {T.DOLOR_ABDOMINAL, T.FIEBRE, T.DISNEA}
    if symptom.tipo in urgent_types and symptom.intensidad >= 7:
        severidad, regla = S.URGENTE, "sintoma_alarma"
    elif symptom.tipo in urgent_types or symptom.intensidad >= 7:
        severidad, regla = S.ATENCION, "sintoma"
    else:
        return []
    return [
        _alert(
            symptom,
            p,
            severidad,
            Alert.Categoria.SINTOMA,
            regla,
            f"{symptom.get_tipo_display()} con intensidad {symptom.intensidad}/10.",
        )
    ]


def evaluate_fluid(intake: FluidIntake) -> list[Alert]:
    """Solo si el doctor activó las alertas de líquidos para el paciente. Una por día."""
    p = effective_params(intake.paciente)
    if not p.liquidos_activo:
        return []
    day = timezone.localtime(intake.fecha_hora).date()
    start, end = day_bounds(day)
    total = (
        FluidIntake.objects.filter(
            paciente=intake.paciente, fecha_hora__range=(start, end)
        ).aggregate(total=Sum("cantidad_ml"))["total"]
        or 0
    )
    limit = fluid_limit(intake.paciente)
    already = Alert.objects.filter(
        paciente=intake.paciente, regla="limite_liquidos", creada_en__range=(start, end)
    ).exists()
    if total >= limit and not already:
        return [
            _alert(
                intake,
                p,
                Alert.Severidad.INFO,
                Alert.Categoria.LIQUIDOS,
                "limite_liquidos",
                f"Llegó al límite de líquidos fijado ({limit} ml): {total} ml hoy.",
            )
        ]
    return []


EVALUATORS = {
    DialysisExchange: evaluate_exchange,
    VitalSign: evaluate_vital,
    Symptom: evaluate_symptom,
    FluidIntake: evaluate_fluid,
}


def evaluate(record) -> list[Alert]:
    return EVALUATORS[type(record)](record)


# --- Flujo de alertas del equipo -------------------------------------------------------------


def change_alert_state(alert: Alert, user, estado: str, accion: str = "") -> Alert:
    """nueva → revisada → atendida, y reabrir (→ nueva). La acción tomada se conserva."""
    now = timezone.now()
    E = Alert.Estado
    if accion:
        alert.nota_atencion = accion
    if estado == E.REVISADA:
        alert.revisada_por, alert.revisada_en = user, now
    elif estado == E.ATENDIDA:
        alert.atendida_por, alert.atendida_en = user, now
        if alert.revisada_en is None:
            alert.revisada_por, alert.revisada_en = user, now
    elif estado == E.NUEVA:
        alert.atendida_por, alert.atendida_en = None, None
        alert.revisada_por, alert.revisada_en = None, None
    alert.estado = estado
    alert.save()
    return alert


# --- Resumen del día e historial -------------------------------------------------------------


def day_bounds(day):
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(day, time.min), tz)
    return start, start + timedelta(days=1) - timedelta(microseconds=1)


def prescription_of(patient: Patient):
    return getattr(patient, "prescripcion", None) if hasattr(patient, "prescripcion") else None


def fluid_limit(patient: Patient) -> int:
    """Límite propio de los parámetros de alerta, si no el de la prescripción, si no el general."""
    own = effective_params(patient).limite_liquidos_ml
    if own:
        return own
    prescription = prescription_of(patient)
    return prescription.limite_liquidos_ml if prescription else settings.DEFAULT_FLUID_LIMIT_ML


def expected_exchanges(patient: Patient) -> int:
    prescription = prescription_of(patient)
    return prescription.intercambios_por_dia if prescription else 0


def _format_hour(hhmm: str) -> str:
    hour, minute = (int(part) for part in hhmm.split(":"))
    suffix = "a. m." if hour < 12 else "p. m."
    return f"{(hour % 12) or 12}:{minute:02d} {suffix}"


def build_dashboard(patient: Patient, now=None) -> dict:
    """Resumen del día del paciente (pantallas Inicio y Alertas de la app móvil)."""
    now = timezone.localtime(now or timezone.now())
    today = now.date()
    start, end = day_bounds(today)
    prescription = prescription_of(patient)

    exchanges_today = DialysisExchange.objects.filter(
        paciente=patient, fecha_hora__range=(start, end)
    )
    done = exchanges_today.count()
    total = prescription.intercambios_por_dia if prescription else 0
    schedule = list(prescription.horarios) if prescription else []

    week_start, _ = day_bounds(today - timedelta(days=6))
    weights = VitalSign.objects.filter(
        paciente=patient, peso_kg__isnull=False, fecha_hora__range=(week_start, end)
    ).order_by("fecha_hora")
    weight_by_day = {}
    for vital in weights:
        weight_by_day[timezone.localtime(vital.fecha_hora).date()] = vital.peso_kg

    pressure = (
        VitalSign.objects.filter(paciente=patient, presion_sistolica__isnull=False)
        .order_by("-fecha_hora")
        .first()
    )
    temperature = (
        VitalSign.objects.filter(paciente=patient, temperatura_c__isnull=False)
        .order_by("-fecha_hora")
        .first()
    )
    intake = (
        FluidIntake.objects.filter(paciente=patient, fecha_hora__range=(start, end)).aggregate(
            total=Sum("cantidad_ml")
        )["total"]
        or 0
    )

    pending = None
    if done < total and schedule:
        upcoming = [h for h in sorted(schedule) if h >= now.strftime("%H:%M")]
        next_hour = upcoming[0] if upcoming else sorted(schedule)[-1]
        pending = f"Pendiente hoy: intercambio de las {_format_hour(next_hour)}"
    elif today not in weight_by_day:
        pending = "Pendiente hoy: registrar tu peso"

    alerts = Alert.objects.filter(paciente=patient).exclude(estado=Alert.Estado.ATENDIDA)[:5]

    return {
        "paciente": {"id": patient.pk, "nombre": patient.usuario.nombre},
        "fecha": today,
        "intercambios": {
            "realizados": done,
            "total": total,
            "horario": [_format_hour(h) for h in schedule],
        },
        "peso": {
            "hoy_kg": weight_by_day.get(today),
            "ayer_kg": weight_by_day.get(today - timedelta(days=1)),
        },
        "peso_semana": [{"dia": day, "kg": kg} for day, kg in sorted(weight_by_day.items())],
        "presion": (
            {
                "sistolica": pressure.presion_sistolica,
                "diastolica": pressure.presion_diastolica,
                "fecha_hora": pressure.fecha_hora,
            }
            if pressure
            else None
        ),
        "temperatura_c": temperature.temperatura_c if temperature else None,
        "balance_ml": exchanges_today.aggregate(total=Sum("balance_ml"))["total"] or 0,
        "liquidos": {"ingeridos_ml": intake, "limite_ml": fluid_limit(patient)},
        "pendiente": pending,
        "alertas": [
            {
                "id": a.pk,
                "severidad": a.severidad,
                "mensaje": a.mensaje,
                "creada_en": a.creada_en,
                "leida": a.leida_en is not None,
            }
            for a in alerts
        ],
        "consentimiento_vigente": has_current_consent(patient),
    }


def build_history(patient: Patient, days: int) -> list[dict]:
    """Serie diaria para gráficos: peso, presión, balance, intercambios y líquidos."""
    today = timezone.localdate()
    first = today - timedelta(days=days - 1)
    start, _ = day_bounds(first)
    _, end = day_bounds(today)
    rows = {
        first + timedelta(days=i): {
            "fecha": first + timedelta(days=i),
            "peso_kg": None,
            "sistolica": None,
            "diastolica": None,
            "balance_ml": 0,
            "intercambios": 0,
            "liquidos_ml": 0,
        }
        for i in range(days)
    }
    pressures = defaultdict(list)
    for v in VitalSign.objects.filter(paciente=patient, fecha_hora__range=(start, end)).order_by(
        "fecha_hora"
    ):
        row = rows[timezone.localtime(v.fecha_hora).date()]
        if v.peso_kg is not None:
            row["peso_kg"] = v.peso_kg
        if v.presion_sistolica is not None:
            pressures[row["fecha"]].append((v.presion_sistolica, v.presion_diastolica or 0))
    for day, values in pressures.items():
        rows[day]["sistolica"] = round(sum(s for s, _ in values) / len(values))
        rows[day]["diastolica"] = round(sum(d for _, d in values) / len(values))
    for e in DialysisExchange.objects.filter(paciente=patient, fecha_hora__range=(start, end)):
        row = rows[timezone.localtime(e.fecha_hora).date()]
        row["balance_ml"] += e.balance_ml
        row["intercambios"] += 1
    for f in FluidIntake.objects.filter(paciente=patient, fecha_hora__range=(start, end)):
        rows[timezone.localtime(f.fecha_hora).date()]["liquidos_ml"] += f.cantidad_ml
    return list(rows.values())


# --- Estado del paciente y cumplimiento ------------------------------------------------------

STATUS_URGENT, STATUS_ATTENTION, STATUS_STABLE = "urgente", "atencion", "estable"
PATIENT_STATUS_CHOICES = [
    (STATUS_URGENT, "Urgente"),
    (STATUS_ATTENTION, "Atención"),
    (STATUS_STABLE, "Estable"),
]
COMPLIANCE_ATTENTION_BELOW = 60
NEVER = datetime(2000, 1, 1, tzinfo=UTC)


def _period_start(days: int, offset_days: int = 0):
    """Inicio del período de `days` días que termina hoy (o `offset_days` antes)."""
    first = timezone.localdate() - timedelta(days=days - 1 + offset_days)
    return day_bounds(first)[0], day_bounds(timezone.localdate() - timedelta(days=offset_days))[1]


def _count(qs):
    return Coalesce(
        Subquery(
            qs.values("paciente").annotate(n=Count("pk")).values("n")[:1],
            output_field=IntegerField(),
        ),
        0,
    )


def compliance_expression(days: int, offset_days: int = 0):
    """Cumplimiento (%) del período como expresión SQL para anotar pacientes.

    DEFINICIÓN DE PRUEBA, todavía no consultada con el equipo clínico. Cambiarla solo aquí:
      esperados = (intercambios del plan + 1 registro de signos) × días
                  · DPCA: intercambios_por_dia de la prescripción
                  · DPA: 1 sesión por noche
                  · sin prescripción: 0 intercambios (solo se esperan los signos)
      recibidos = intercambios (hasta lo esperado) + días con al menos un registro de signos
    """
    start, end = _period_start(days, offset_days)
    tz = timezone.get_current_timezone()
    exchanges = _count(
        DialysisExchange.objects.filter(paciente=OuterRef("pk"), fecha_hora__range=(start, end))
    )
    vital_days = Coalesce(
        Subquery(
            VitalSign.objects.filter(paciente=OuterRef("pk"), fecha_hora__range=(start, end))
            .annotate(dia=TruncDate("fecha_hora", tzinfo=tz))
            .values("paciente")
            .annotate(n=Count("dia", distinct=True))
            .values("n")[:1],
            output_field=IntegerField(),
        ),
        0,
    )
    per_day = Case(
        When(prescripcion__modalidad="DPA", then=Value(1)),
        When(prescripcion__isnull=False, then=F("prescripcion__intercambios_por_dia")),
        default=Value(0),
        output_field=IntegerField(),
    )
    received = Least(exchanges, per_day * days) + Least(vital_days, Value(days))
    expected = (per_day + 1) * days
    return Cast(received * 100, FloatField()) / Cast(expected, FloatField())


def _last_record(model):
    return Coalesce(
        Subquery(
            model.objects.filter(paciente=OuterRef("pk"))
            .values("paciente")
            .annotate(m=Max("fecha_hora"))
            .values("m")[:1]
        ),
        Value(NEVER),
    )


def annotate_clinical_status(qs, days: int = 7):
    """Agrega a cada paciente: alertas abiertas, cumplimiento, último registro y estado.

    Estado: urgente si tiene una alerta urgente sin atender; atención si tiene alertas de
    atención abiertas o cumplimiento < 60 %; si no, estable.
    """
    open_alerts = Alert.objects.filter(paciente=OuterRef("pk")).exclude(
        estado=Alert.Estado.ATENDIDA
    )
    return qs.annotate(
        alertas_pendientes=_count(open_alerts),
        alertas_urgentes=_count(open_alerts.filter(severidad=Alert.Severidad.URGENTE)),
        alertas_atencion=_count(open_alerts.filter(severidad=Alert.Severidad.ATENCION)),
        cumplimiento=compliance_expression(days),
        ultimo_registro_raw=Greatest(
            _last_record(DialysisExchange),
            _last_record(VitalSign),
            _last_record(FluidIntake),
            _last_record(Symptom),
        ),
    ).annotate(
        estado=Case(
            When(alertas_urgentes__gt=0, then=Value(STATUS_URGENT)),
            When(
                Q(alertas_atencion__gt=0) | Q(cumplimiento__lt=COMPLIANCE_ATTENTION_BELOW),
                then=Value(STATUS_ATTENTION),
            ),
            default=Value(STATUS_STABLE),
            output_field=CharField(),
        )
    )


def no_records_cutoff():
    return timezone.now() - timedelta(hours=settings.NO_RECORDS_HOURS)


def last_record_value(raw):
    """El último registro anotado, o None si el paciente nunca registró nada."""
    return None if raw is None or raw <= NEVER else raw


# --- Agregados del panel ---------------------------------------------------------------------


def build_summary(patients_qs, days: int = 1) -> dict:
    """Métricas del panel del doctor sobre los pacientes que puede ver.

    `days` es el período elegido (1 = hoy, 7, 30) para el cumplimiento y los registros.
    """
    start, end = day_bounds(timezone.localdate())
    active = patients_qs.filter(activo=True)
    patient_ids = list(active.values_list("pk", flat=True))

    exchanges_today = DialysisExchange.objects.filter(
        paciente_id__in=patient_ids, fecha_hora__range=(start, end)
    )
    expected = sum(
        1 if p.prescripcion.modalidad == "DPA" else p.prescripcion.intercambios_por_dia
        for p in active.select_related("prescripcion")
        if hasattr(p, "prescripcion")
    )
    done = exchanges_today.count()
    with_records = set(exchanges_today.values_list("paciente_id", flat=True)) | set(
        VitalSign.objects.filter(
            paciente_id__in=patient_ids, fecha_hora__range=(start, end)
        ).values_list("paciente_id", flat=True)
    )

    rows = list(
        annotate_clinical_status(active, days).values(
            "estado", "cumplimiento", "ultimo_registro_raw"
        )
    )
    previous = list(
        active.annotate(c=compliance_expression(days, offset_days=days)).values_list("c", flat=True)
    )
    cutoff = no_records_cutoff()

    def mean(values):
        values = [v for v in values if v is not None]
        return round(sum(values) / len(values)) if values else None

    open_alerts = Alert.objects.filter(paciente_id__in=patient_ids).exclude(
        estado=Alert.Estado.ATENDIDA
    )
    new_alerts = open_alerts.filter(estado=Alert.Estado.NUEVA)
    S = Alert.Severidad
    return {
        "periodo_dias": days,
        "pacientes_activos": len(patient_ids),
        "pacientes_con_plan": active.filter(prescripcion__isnull=False).count(),
        "intercambios_hoy": done,
        "intercambios_esperados_hoy": expected,
        "adherencia_hoy_pct": round(done * 100 / expected) if expected else None,
        "pacientes_sin_registro_hoy": len(set(patient_ids) - with_records),
        "sin_registros_48h": sum(
            1 for r in rows if (last_record_value(r["ultimo_registro_raw"]) or NEVER) < cutoff
        ),
        "cumplimiento_promedio_pct": mean(r["cumplimiento"] for r in rows),
        "cumplimiento_anterior_pct": mean(previous),
        "estado_pacientes": {
            status: sum(1 for r in rows if r["estado"] == status)
            for status in (STATUS_STABLE, STATUS_ATTENTION, STATUS_URGENT)
        },
        "alertas_urgentes_abiertas": open_alerts.filter(severidad=S.URGENTE).count(),
        # Abiertas = no atendidas (incluye revisadas). Por atender = nuevas.
        "alertas_pendientes": {
            "total": open_alerts.count(),
            "urgent": open_alerts.filter(severidad=S.URGENTE).count(),
            "attention": open_alerts.filter(severidad=S.ATENCION).count(),
            "info": open_alerts.filter(severidad=S.INFO).count(),
        },
        "alertas_por_atender": {
            "total": new_alerts.count(),
            "urgent": new_alerts.filter(severidad=S.URGENTE).count(),
            "attention": new_alerts.filter(severidad=S.ATENCION).count(),
            "info": new_alerts.filter(severidad=S.INFO).count(),
        },
    }


def records_by_day(patients_qs, days: int) -> list[dict]:
    """Registros recibidos por día (intercambios, signos, líquidos y síntomas)."""
    today = timezone.localdate()
    first = today - timedelta(days=days - 1)
    start, _ = day_bounds(first)
    _, end = day_bounds(today)
    tz = timezone.get_current_timezone()
    counts = defaultdict(int)
    ids = patients_qs.filter(activo=True).values("pk")
    for model in (DialysisExchange, VitalSign, FluidIntake, Symptom):
        per_day = (
            model.objects.filter(paciente_id__in=ids, fecha_hora__range=(start, end))
            .annotate(dia=TruncDate("fecha_hora", tzinfo=tz))
            .values("dia")
            .annotate(n=Count("pk"))
        )
        for row in per_day:
            counts[row["dia"]] += row["n"]
    return [
        {"fecha": first + timedelta(days=i), "registros": counts.get(first + timedelta(days=i), 0)}
        for i in range(days)
    ]
