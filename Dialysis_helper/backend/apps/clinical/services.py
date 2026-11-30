"""Reglas de alertas y agregados del seguimiento clínico.

IMPORTANTE: los umbrales por defecto (settings.CLINICAL_DEFAULT_RANGES) son de EJEMPLO para el
prototipo. No son criterios clínicos: el equipo de salud define los rangos de cada paciente en
ClinicalThresholds y esos valores tienen prioridad.
"""

from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from apps.accounts.models import Patient
from apps.accounts.services import has_current_consent

from .models import Alert, ClinicalThresholds, DialysisExchange, FluidIntake, Symptom, VitalSign

RANGE_FIELDS = (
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
)


# --- Rangos ----------------------------------------------------------------------------------


def effective_ranges(patient: Patient) -> dict:
    """Rangos del paciente con los valores por defecto donde no haya uno propio."""
    ranges = dict(settings.CLINICAL_DEFAULT_RANGES)
    custom = ClinicalThresholds.objects.filter(paciente=patient).first()
    if custom:
        for field in RANGE_FIELDS:
            value = getattr(custom, field)
            if value is not None:
                ranges[field] = value
    return ranges


def _outside(value, low, high) -> bool:
    if value is None:
        return False
    value = Decimal(str(value))
    return (low is not None and value < Decimal(str(low))) or (
        high is not None and value > Decimal(str(high))
    )


def _alert(record, severidad, categoria, mensaje) -> Alert:
    return Alert.objects.create(
        paciente=record.paciente,
        severidad=severidad,
        categoria=categoria,
        mensaje=mensaje,
        origen_tipo=record._meta.model_name,
        origen_id=record.pk,
    )


# --- Reglas ----------------------------------------------------------------------------------


def evaluate_vital(vital: VitalSign) -> list[Alert]:
    r = effective_ranges(vital.paciente)
    alerts = []
    S = Alert.Severidad
    if _outside(vital.peso_kg, r["peso_min_kg"], r["peso_max_kg"]):
        alerts.append(
            _alert(
                vital,
                S.ATENCION,
                Alert.Categoria.SIGNOS,
                f"Peso fuera del rango indicado: {vital.peso_kg} kg.",
            )
        )
    if _outside(vital.presion_sistolica, r["sistolica_min"], r["sistolica_max"]) or _outside(
        vital.presion_diastolica, r["diastolica_min"], r["diastolica_max"]
    ):
        severe = (vital.presion_sistolica or 0) >= 180 or (vital.presion_diastolica or 0) >= 110
        alerts.append(
            _alert(
                vital,
                S.URGENTE if severe else S.ATENCION,
                Alert.Categoria.SIGNOS,
                f"Presión arterial fuera de rango: "
                f"{vital.presion_sistolica}/{vital.presion_diastolica} mmHg.",
            )
        )
    if _outside(vital.temperatura_c, None, r["temperatura_max_c"]):
        alerts.append(
            _alert(
                vital,
                S.URGENTE,
                Alert.Categoria.SIGNOS,
                f"Temperatura de {vital.temperatura_c} °C. La fiebre puede indicar infección.",
            )
        )
    if _outside(vital.glucosa_mg_dl, r["glucosa_min"], r["glucosa_max"]):
        alerts.append(
            _alert(
                vital,
                S.ATENCION,
                Alert.Categoria.SIGNOS,
                f"Glucosa fuera de rango: {vital.glucosa_mg_dl} mg/dL.",
            )
        )
    return alerts


def evaluate_exchange(exchange: DialysisExchange) -> list[Alert]:
    alerts = []
    S = Alert.Severidad
    A = DialysisExchange.Aspecto
    if exchange.aspecto_efluente == A.TURBIO:
        alerts.append(
            _alert(
                exchange,
                S.URGENTE,
                Alert.Categoria.INTERCAMBIO,
                "Líquido drenado turbio. Puede ser signo de peritonitis: contactar al equipo.",
            )
        )
    elif exchange.aspecto_efluente == A.SANGUINOLENTO:
        alerts.append(
            _alert(exchange, S.ATENCION, Alert.Categoria.INTERCAMBIO, "Líquido drenado con sangre.")
        )
    elif exchange.aspecto_efluente == A.FIBRINA:
        alerts.append(
            _alert(exchange, S.INFO, Alert.Categoria.INTERCAMBIO, "Líquido drenado con fibrina.")
        )

    balance_min = effective_ranges(exchange.paciente)["balance_min_ml"]
    if balance_min is not None and exchange.balance_ml < balance_min:
        alerts.append(
            _alert(
                exchange,
                S.ATENCION,
                Alert.Categoria.INTERCAMBIO,
                f"Balance del intercambio de {exchange.balance_ml} ml: el cuerpo retuvo líquido.",
            )
        )
    return alerts


def evaluate_symptom(symptom: Symptom) -> list[Alert]:
    S = Alert.Severidad
    T = Symptom.Tipo
    urgent_types = {T.DOLOR_ABDOMINAL, T.FIEBRE, T.DISNEA}
    if symptom.tipo in urgent_types and symptom.intensidad >= 7:
        severidad = S.URGENTE
    elif symptom.tipo in urgent_types or symptom.intensidad >= 7:
        severidad = S.ATENCION
    else:
        return []
    return [
        _alert(
            symptom,
            severidad,
            Alert.Categoria.SINTOMA,
            f"{symptom.get_tipo_display()} con intensidad {symptom.intensidad}/10.",
        )
    ]


def evaluate_fluid(intake: FluidIntake) -> list[Alert]:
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
        paciente=intake.paciente,
        categoria=Alert.Categoria.LIQUIDOS,
        creada_en__range=(start, end),
    ).exists()
    if total > limit and not already:
        return [
            _alert(
                intake,
                Alert.Severidad.ATENCION,
                Alert.Categoria.LIQUIDOS,
                f"Ingesta de líquidos del día ({total} ml) supera el límite de {limit} ml.",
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


# --- Agregados -------------------------------------------------------------------------------


def day_bounds(day):
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(day, time.min), tz)
    return start, start + timedelta(days=1) - timedelta(microseconds=1)


def prescription_of(patient: Patient):
    return getattr(patient, "prescripcion", None) if hasattr(patient, "prescripcion") else None


def fluid_limit(patient: Patient) -> int:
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

    alerts = Alert.objects.filter(paciente=patient, atendida_en__isnull=True)[:5]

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


def build_summary(patients_qs) -> dict:
    """Métricas del panel del doctor sobre los pacientes que puede ver."""
    start, end = day_bounds(timezone.localdate())
    active = patients_qs.filter(activo=True)
    patient_ids = list(active.values_list("pk", flat=True))

    exchanges_today = DialysisExchange.objects.filter(
        paciente_id__in=patient_ids, fecha_hora__range=(start, end)
    )
    expected = sum(
        p.prescripcion.intercambios_por_dia
        for p in active.select_related("prescripcion")
        if hasattr(p, "prescripcion")
    )
    done = exchanges_today.count()
    with_records = set(exchanges_today.values_list("paciente_id", flat=True)) | set(
        VitalSign.objects.filter(
            paciente_id__in=patient_ids, fecha_hora__range=(start, end)
        ).values_list("paciente_id", flat=True)
    )
    pending = Alert.objects.filter(paciente_id__in=patient_ids, atendida_en__isnull=True)
    return {
        "pacientes_activos": len(patient_ids),
        "intercambios_hoy": done,
        "intercambios_esperados_hoy": expected,
        "adherencia_hoy_pct": round(done * 100 / expected) if expected else None,
        "pacientes_sin_registro_hoy": len(set(patient_ids) - with_records),
        "alertas_pendientes": {
            "total": pending.count(),
            "urgent": pending.filter(severidad=Alert.Severidad.URGENTE).count(),
            "attention": pending.filter(severidad=Alert.Severidad.ATENCION).count(),
            "info": pending.filter(severidad=Alert.Severidad.INFO).count(),
        },
    }
