"""Crea cuentas y registros SINTÉTICOS equivalentes a los del prototipo del panel clínico.

Uso:  python manage.py seed_demo [--password CLAVE] [--dias 30] [--reset]

- Dra. Laura Gómez con 8 pacientes (los del prototipo), sus cuidadores, planes, 30 días de
  registros, parámetros de alerta v1.2 y las 5 alertas del prototipo.
- Un segundo doctor sin pacientes y un administrador, para probar permisos.
- Doctores y administrador tienen el segundo factor activo. Para entrar en desarrollo define
  MFA_DEMO_CODE (por ejemplo 123456) con DJANGO_DEBUG=True; en producción no funciona.

Todos los datos son inventados (correos @demo.dphogar.local, teléfonos 809-555-01xx).
Nunca uses este comando con datos de pacientes reales.
"""

import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import pyotp
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import (
    Consent,
    Doctor,
    Invitation,
    OtpChallenge,
    Patient,
    PatientCaregiver,
    Role,
    User,
)
from apps.clinical import services
from apps.clinical.models import (
    Alert,
    AlertParams,
    ClinicalThresholds,
    DialysisExchange,
    FluidIntake,
    Prescription,
    Symptom,
    VitalSign,
)

DOMAIN = "demo.dphogar.local"
DPCA_HOURS = ["08:00", "12:00", "16:00", "21:00"]
DPA_HOURS = ["21:00"]


@dataclass
class Demo:
    nombre: str
    edad: int
    sexo: str
    inicio: date
    cuidador: tuple[str, str] | None
    cumplimiento: float  # probabilidad de que llegue cada registro esperado
    peso: float
    sistolica: int


# Los 8 pacientes del prototipo (docs/referencia). Índices 2 y 5 usan DPA (cicladora).
PATIENTS = [
    Demo(
        "María Rodríguez", 62, "F", date(2025, 3, 10), ("Laura Rodríguez", "Hija"), 0.88, 64.2, 124
    ),
    Demo("José Peña", 58, "M", date(2026, 1, 15), ("Marta de Peña", "Esposa"), 0.93, 71.5, 128),
    Demo("Ana Castillo", 71, "F", date(2025, 8, 4), ("Julio Castillo", "Hijo"), 0.79, 66.8, 122),
    Demo("Luis Féliz", 49, "M", date(2026, 5, 20), None, 0.75, 74.1, 126),
    Demo("Carmen Báez", 66, "F", date(2024, 11, 2), ("Elena Báez", "Hermana"), 0.95, 59.4, 120),
    Demo("Rafael Núñez", 74, "M", date(2026, 2, 12), ("Sofía Núñez", "Nieta"), 0.84, 69.9, 130),
    Demo("Rosa Medina", 55, "F", date(2025, 7, 7), ("Carlos Medina", "Esposo"), 0.97, 62.0, 118),
    Demo("Pedro Jiménez", 68, "M", date(2025, 9, 1), ("Ana Jiménez", "Hija"), 0.90, 77.3, 127),
]
SOLUTIONS = ["2.5", "1.5", "icodextrina"]


class Command(BaseCommand):
    help = "Crea los datos sintéticos del prototipo del panel clínico (8 pacientes, 5 alertas)."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="DemoDP-2026!", help="Clave de todas las cuentas")
        parser.add_argument("--dias", type=int, default=30, help="Días de historial")
        parser.add_argument("--reset", action="store_true", help="Borra antes las cuentas demo")

    @transaction.atomic
    def handle(self, *args, password, dias, reset, **options):
        self.rng = random.Random(2026)
        self.password = password
        if reset:
            self._reset()
        self.roles = {r.codigo: r for r in Role.objects.all()}
        self.now = timezone.localtime()

        admin = self._user("admin", "Administración Demo", "administrador", staff=True)
        laura = self._user("doctora", "Dra. Laura Gómez", "doctor", "809-555-0100", staff=True)
        doctor, _ = Doctor.objects.get_or_create(
            usuario=laura, defaults={"especialidad": "Nefrología", "centro": "Clínica Renal Demo"}
        )
        herrera = self._user("doctor2", "Dr. Manuel Herrera", "doctor", "809-555-0101", staff=True)
        Doctor.objects.get_or_create(
            usuario=herrera, defaults={"especialidad": "Nefrología", "centro": "Clínica Renal Demo"}
        )

        patients = []
        for index, demo in enumerate(PATIENTS, start=1):
            patient, created = self._patient(index, demo, doctor)
            patients.append(patient)
            if created:
                self._plan_and_params(index - 1, patient, laura)
                self._history(index - 1, patient, demo, dias)
        if not Alert.objects.filter(paciente__in=patients).exists():
            self._alerts(patients)

        self.stdout.write(self.style.SUCCESS("Datos sintéticos listos (8 pacientes, 5 alertas)."))
        self.stdout.write(f"Clave de todas las cuentas: {password}")
        self.stdout.write("Panel web (segundo factor):")
        for user in (laura, herrera, admin):
            self.stdout.write(f"  - {user.correo}")
        if settings.DEBUG and settings.MFA_DEMO_CODE:
            self.stdout.write(f"  Código de verificación de prueba: {settings.MFA_DEMO_CODE}")
        else:
            self.stdout.write(
                self.style.WARNING(
                    "  Define MFA_DEMO_CODE con DJANGO_DEBUG=True para entrar sin app de "
                    "autenticación, o pide al administrador que restablezca el segundo factor."
                )
            )
        self.stdout.write("App móvil: paciente1..8@ y cuidador@ (cuida a María Rodríguez).")

    # --- cuentas -----------------------------------------------------------------------------

    def _user(self, local, nombre, rol, telefono="", staff=False):
        user, created = User.objects.get_or_create(
            correo=f"{local}@{DOMAIN}",
            defaults={"nombre": nombre, "rol": self.roles[rol], "telefono": telefono},
        )
        if created:
            user.set_password(self.password)
            if staff:
                # Segundo factor ya activo: en desarrollo se entra con MFA_DEMO_CODE.
                user.mfa_secreto = pyotp.random_base32()
                user.mfa_activo = True
            user.is_staff = rol == "administrador"
            user.save()
        return user

    def _patient(self, index, demo, doctor):
        user = self._user(f"paciente{index}", demo.nombre, "paciente", f"809-555-01{10 + index}")
        born = date(self.now.year - demo.edad, 1 + index, 10)
        patient, created = Patient.objects.get_or_create(
            usuario=user,
            defaults={
                "doctor": doctor,
                "fecha_nacimiento": born,
                "sexo": demo.sexo,
                "fecha_inicio_dialisis": demo.inicio,
            },
        )
        Consent.objects.get_or_create(
            paciente=patient,
            version_texto=settings.CONSENT_VERSION,
            defaults={"aceptado_por": user, "aceptado_en": self.now - timedelta(days=40)},
        )
        if demo.cuidador:
            local = "cuidador" if index == 1 else f"cuidador{index}"
            caregiver = self._user(local, demo.cuidador[0], "cuidador", f"809-555-01{30 + index}")
            PatientCaregiver.objects.get_or_create(
                paciente=patient,
                cuidador=caregiver,
                defaults={"relacion": demo.cuidador[1], "fecha_inicio": demo.inicio},
            )
        return patient, created

    # --- plan y parámetros -------------------------------------------------------------------

    def _plan_and_params(self, i, patient, author):
        dpa = i % 3 == 2
        Prescription.objects.create(
            paciente=patient,
            modalidad="DPA" if dpa else "DPCA",
            intercambios_por_dia=1 if dpa else 4,
            horarios=DPA_HOURS if dpa else DPCA_HOURS,
            volumen_ml=2000,
            concentracion=SOLUTIONS[i % 3],
            limite_liquidos_ml=1000,
            notas="Cicladora nocturna, 10 000 ml por noche." if dpa else "",
            actualizada_por=author,
        )
        # v1.0 → v1.1 → v1.2, como en el prototipo ("Regla v1.2 · 12 oct. 2026").
        services.save_new_params(patient, author, {"presion_alta_max": 140})
        services.save_new_params(patient, author, {"presion_alta_max": 150})
        params = services.save_new_params(
            patient,
            author,
            {
                "presion_alta_min": 90,
                "presion_baja_max": 95,
                "temperatura_max_c": 38,
                "ganancia_peso_48h_kg": 1.5,
                "liquidos_activo": i == 2,
                "limite_liquidos_ml": 1000 if i == 2 else None,
                "horarios_recordatorio": DPA_HOURS if dpa else DPCA_HOURS,
            },
        )
        stamp = timezone.make_aware(datetime(self.now.year, 10, 12, 9, 30))
        AlertParams.objects.filter(paciente=patient).update(creado_en=stamp)
        return params

    # --- registros ---------------------------------------------------------------------------

    def _at(self, day: date, hhmm: str, jitter: int = 20):
        moment = timezone.make_aware(datetime.combine(day, time.fromisoformat(hhmm)))
        return moment + timedelta(minutes=self.rng.randint(0, jitter))

    @staticmethod
    def _arrives(k: int, rate: float) -> bool:
        """¿Llega el registro esperado número k? Reparte las faltas de forma pareja (no al azar)
        para que cualquier ventana de días quede cerca del cumplimiento del prototipo."""
        return (k * 0.6180339887) % 1 < rate

    def _history(self, i, patient, demo, dias):
        rng = self.rng
        author = patient.usuario
        k = i * 7
        hours = DPA_HOURS if i % 3 == 2 else DPCA_HOURS
        for offset in range(dias - 1, -1, -1):
            day = self.now.date() - timedelta(days=offset)
            d = dias - 1 - offset
            # Luis (índice 3) no registra nada desde hace 3 días.
            if i == 3 and offset < 3:
                continue
            for hhmm in hours:
                moment = self._at(day, hhmm)
                k += 1
                if moment > self.now or not self._arrives(k, demo.cumplimiento):
                    continue
                DialysisExchange.objects.create(
                    paciente=patient,
                    registrado_por=author,
                    fecha_hora=moment,
                    concentracion=SOLUTIONS[i % 3],
                    volumen_infundido_ml=10000 if i % 3 == 2 else 2000,
                    volumen_drenado_ml=(10000 if i % 3 == 2 else 2000) + rng.randint(100, 600),
                )
            moment = self._at(day, "08:10", 5)
            k += 1
            if moment > self.now or not self._arrives(k, demo.cumplimiento):
                continue
            weight = demo.peso + 0.4 * (d % 8 - 4) / 4 + rng.uniform(-0.25, 0.25)
            if i == 2:  # Ana: ganancia de peso sostenida
                weight += 0.045 * d
            sys = demo.sistolica + rng.randint(-5, 5)
            dia = 76 + rng.randint(-4, 4)
            if i == 1 and offset <= 4:  # José: presión alta en los últimos días
                sys, dia = 150 + (4 - offset) * 4, 92 + (4 - offset)
            VitalSign.objects.create(
                paciente=patient,
                registrado_por=author,
                fecha_hora=moment,
                peso_kg=round(weight, 1),
                presion_sistolica=sys,
                presion_diastolica=dia,
                temperatura_c=round(36.5 + rng.uniform(-0.3, 0.3), 1),
            )
            FluidIntake.objects.create(
                paciente=patient,
                registrado_por=author,
                fecha_hora=moment + timedelta(hours=2),
                tipo="agua",
                cantidad_ml=rng.choice([250, 300, 400]),
            )

    def _recent(self, minutes: int, hhmm: str | None = None):
        """Hoy a la hora indicada si ya pasó; si no, hace `minutes` minutos."""
        if hhmm:
            moment = self._at(self.now.date(), hhmm, 0)
            if moment <= self.now:
                return moment
        return self.now - timedelta(minutes=minutes)

    def _alerts(self, patients):
        maria, jose, ana, luis = patients[0], patients[1], patients[2], patients[3]
        S, C = Alert.Severidad, Alert.Categoria

        fever_at = self._recent(12, "19:40")
        fever = VitalSign.objects.create(
            paciente=maria, registrado_por=maria.usuario, fecha_hora=fever_at, temperatura_c=38.1
        )
        Symptom.objects.create(
            paciente=maria,
            registrado_por=maria.usuario,
            fecha_hora=fever_at,
            tipo="dolor_abdominal",
            intensidad=6,
            notas="Registro sintético de prueba.",
        )
        fluid_at = self._recent(60, "17:15")
        fluid = FluidIntake.objects.create(
            paciente=ana,
            registrado_por=ana.usuario,
            fecha_hora=fluid_at,
            tipo="agua",
            cantidad_ml=700,
        )
        rows = [
            (
                maria,
                S.URGENTE,
                C.SINTOMA,
                "sintoma_alarma",
                "1.2",
                "Temperatura de 38,1 °C con dolor abdominal registrado.",
                fever,
                12,
                "nueva",
                "",
            ),
            (
                jose,
                S.ATENCION,
                C.SIGNOS,
                "presion_fuera_rango",
                "1.2",
                "Presión alta por encima de 150 mmHg en 3 registros seguidos.",
                None,
                35,
                "nueva",
                "",
            ),
            (
                ana,
                S.ATENCION,
                C.SIGNOS,
                "ganancia_peso",
                "1.1",
                "Ganancia de peso de 1,4 kg en 7 días.",
                None,
                180,
                "revisada",
                "",
            ),
            (
                luis,
                S.INFO,
                C.ADHERENCIA,
                "sin_registros",
                "1.0",
                "Sin registros desde hace 3 días.",
                None,
                None,
                "nueva",
                "",
            ),
            (
                ana,
                S.INFO,
                C.LIQUIDOS,
                "limite_liquidos",
                "1.2",
                "Llegó al límite de líquidos fijado (1000 ml).",
                fluid,
                None,
                "atendida",
                "Se le indicó por mensaje mantener el límite.",
            ),
        ]
        doctor_user = maria.doctor.usuario
        for patient, sev, cat, rule, version, text, origin, minutes, state, action in rows:
            alert = Alert.objects.create(
                paciente=patient,
                severidad=sev,
                categoria=cat,
                regla=rule,
                version_regla=version,
                mensaje=text,
                origen_tipo=origin._meta.model_name if origin else "",
                origen_id=origin.pk if origin else None,
                estado=state,
                nota_atencion=action,
            )
            created = (
                self.now - timedelta(minutes=minutes)
                if minutes
                else (origin.fecha_hora if origin else self._recent(240, "08:00"))
            )
            extra = {"creada_en": created}
            if state in ("revisada", "atendida"):
                extra.update(revisada_por=doctor_user, revisada_en=created + timedelta(minutes=5))
            if state == "atendida":
                extra.update(atendida_por=doctor_user, atendida_en=created + timedelta(minutes=20))
            Alert.objects.filter(pk=alert.pk).update(**extra)

    # --- limpieza ----------------------------------------------------------------------------

    def _reset(self):
        """Borra en orden las cuentas demo (varias relaciones están protegidas)."""
        from apps.audit.models import AuditLog

        users = User.objects.filter(correo__endswith=f"@{DOMAIN}")
        patients = Patient.objects.filter(usuario__in=users)
        AuditLog.objects.filter(usuario__in=users).delete()
        Consent.objects.filter(paciente__in=patients).delete()
        for model in (DialysisExchange, VitalSign, FluidIntake, Symptom, Alert):
            model.objects.filter(paciente__in=patients).delete()
        for model in (Prescription, AlertParams, ClinicalThresholds):
            model.objects.filter(paciente__in=patients).delete()
        Invitation.objects.filter(creada_por__in=users).delete()
        OtpChallenge.objects.filter(usuario__in=users).delete()
        PatientCaregiver.objects.filter(cuidador__in=users).delete()
        patients.delete()
        Doctor.objects.filter(usuario__in=users).delete()
        users.delete()
