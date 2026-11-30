"""Crea cuentas y registros SINTÉTICOS para probar la web y la app móvil.

Uso:  python manage.py seed_demo [--password CLAVE] [--dias 14] [--reset]

Todos los datos son inventados (correos @demo.dphogar.local, teléfonos 809-555-01xx).
Nunca uses este comando con datos de pacientes reales.
"""

import random
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Consent, Doctor, Patient, PatientCaregiver, Role, User
from apps.clinical import services
from apps.clinical.models import (
    Alert,
    DialysisExchange,
    FluidIntake,
    Prescription,
    Symptom,
    VitalSign,
)

DOMAIN = "demo.dphogar.local"
PATIENTS = [
    ("María Rodríguez", date(1968, 4, 12), 68.0),
    ("José Martínez", date(1955, 9, 3), 74.5),
    ("Ana Pérez", date(1979, 1, 25), 59.2),
    ("Luis Gómez", date(1961, 11, 8), 81.0),
    ("Carmen Díaz", date(1972, 6, 30), 63.4),
]
SCHEDULE = ["08:00", "12:00", "16:00", "20:00"]


class Command(BaseCommand):
    help = "Crea un doctor, pacientes, un cuidador y registros sintéticos de prueba."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="DemoDP-2026!", help="Clave de todas las cuentas")
        parser.add_argument("--dias", type=int, default=14, help="Días de historial")
        parser.add_argument("--reset", action="store_true", help="Borra antes las cuentas demo")

    @transaction.atomic
    def handle(self, *args, password, dias, reset, **options):
        rng = random.Random(42)
        if reset:
            self._reset()

        roles = {r.codigo: r for r in Role.objects.all()}

        def user(correo, nombre, rol, telefono=""):
            obj, created = User.objects.get_or_create(
                correo=f"{correo}@{DOMAIN}",
                defaults={"nombre": nombre, "rol": roles[rol], "telefono": telefono},
            )
            if created:
                obj.set_password(password)
                obj.save()
            return obj

        admin = user("admin", "Administración Demo", "administrador")
        admin.is_staff = True
        admin.save(update_fields=["is_staff"])

        doctor_user = user("doctora", "Dra. Carmen Ortiz", "doctor", "809-555-0100")
        doctor, _ = Doctor.objects.get_or_create(
            usuario=doctor_user,
            defaults={"especialidad": "Nefrología", "centro": "Centro Renal Demo"},
        )

        now = timezone.localtime()
        for index, (nombre, born, base_weight) in enumerate(PATIENTS, start=1):
            pu = user(f"paciente{index}", nombre, "paciente", f"809-555-01{10 + index}")
            patient, created = Patient.objects.get_or_create(
                usuario=pu, defaults={"doctor": doctor, "fecha_nacimiento": born}
            )
            Prescription.objects.get_or_create(
                paciente=patient,
                defaults={
                    "horarios": SCHEDULE,
                    "intercambios_por_dia": len(SCHEDULE),
                    "actualizada_por": doctor_user,
                },
            )
            Consent.objects.get_or_create(
                paciente=patient,
                version_texto=settings.CONSENT_VERSION,
                defaults={"aceptado_por": pu, "aceptado_en": now - timedelta(days=dias)},
            )
            if not created:
                continue
            self._history(rng, patient, pu, base_weight, dias, now, risky=index in (2, 4))

        first = Patient.objects.get(usuario__correo=f"paciente1@{DOMAIN}")
        caregiver = user("cuidador", "Pedro Rodríguez", "cuidador", "809-555-0120")
        PatientCaregiver.objects.get_or_create(
            paciente=first,
            cuidador=caregiver,
            defaults={"relacion": "Hijo", "fecha_inicio": now.date() - timedelta(days=dias)},
        )

        self.stdout.write(self.style.SUCCESS("Datos sintéticos listos."))
        self.stdout.write(f"Clave de todas las cuentas: {password}")
        for correo in ["admin", "doctora", "paciente1", "cuidador"]:
            self.stdout.write(f"  - {correo}@{DOMAIN}")

    def _reset(self):
        """Borra en orden las cuentas demo (varias relaciones están protegidas)."""
        from apps.accounts.models import Invitation

        users = User.objects.filter(correo__endswith=f"@{DOMAIN}")
        patients = Patient.objects.filter(usuario__in=users)
        Consent.objects.filter(paciente__in=patients).delete()
        for model in (DialysisExchange, VitalSign, FluidIntake, Symptom, Alert):
            model.objects.filter(paciente__in=patients).delete()
        Prescription.objects.filter(paciente__in=patients).delete()
        Invitation.objects.filter(creada_por__in=users).delete()
        PatientCaregiver.objects.filter(cuidador__in=users).delete()
        patients.delete()
        users.delete()

    def _history(self, rng, patient, author, base_weight, dias, now, risky):
        tz = timezone.get_current_timezone()
        for offset in range(dias, -1, -1):
            day = now.date() - timedelta(days=offset)
            weight = base_weight + rng.uniform(-0.6, 0.6) + (0.25 * (dias - offset) if risky else 0)
            for hhmm in SCHEDULE:
                moment = timezone.make_aware(datetime.combine(day, time.fromisoformat(hhmm)), tz)
                if moment > now or (offset > 0 and rng.random() < 0.06):
                    continue
                infused = 2000
                aspect = "claro"
                if risky and offset == 0 and hhmm == "08:00":
                    aspect = "turbio"
                exchange = DialysisExchange.objects.create(
                    paciente=patient,
                    registrado_por=author,
                    fecha_hora=moment + timedelta(minutes=rng.randint(0, 25)),
                    concentracion="1.5",
                    volumen_infundido_ml=infused,
                    volumen_drenado_ml=infused + rng.randint(-250, 350),
                    aspecto_efluente=aspect,
                )
                if offset <= 2:
                    services.evaluate(exchange)
            morning = timezone.make_aware(datetime.combine(day, time(7, 30)), tz)
            if morning <= now:
                vital = VitalSign.objects.create(
                    paciente=patient,
                    registrado_por=author,
                    fecha_hora=morning,
                    peso_kg=round(weight, 1),
                    presion_sistolica=rng.randint(118, 150 if risky else 136),
                    presion_diastolica=rng.randint(70, 92 if risky else 86),
                    temperatura_c=round(rng.uniform(36.2, 37.1), 1),
                )
                if offset <= 2:
                    services.evaluate(vital)
                FluidIntake.objects.create(
                    paciente=patient,
                    registrado_por=author,
                    fecha_hora=morning + timedelta(hours=1),
                    tipo="agua",
                    cantidad_ml=rng.choice([250, 300, 400]),
                )
        if risky:
            symptom = Symptom.objects.create(
                paciente=patient,
                registrado_por=author,
                fecha_hora=now - timedelta(hours=2),
                tipo="dolor_abdominal",
                intensidad=7,
                notas="Registro sintético de prueba.",
            )
            services.evaluate(symptom)
        Alert.objects.filter(paciente=patient, creada_en__lt=now - timedelta(days=2)).delete()
