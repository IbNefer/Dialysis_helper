import uuid

from django.conf import settings
from django.db import models

from apps.accounts.models import Patient


class AuditLog(models.Model):
    """Quién leyó o cambió la ficha de un paciente, cuándo y desde dónde.

    No guarda el contenido clínico ni los parámetros de la URL: solo la ruta (con UUID).
    """

    class Accion(models.TextChoices):
        LECTURA = "lectura", "Lectura"
        CREACION = "creacion", "Creación"
        CAMBIO = "cambio", "Cambio"
        ELIMINACION = "eliminacion", "Eliminación"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    accion = models.CharField(max_length=12, choices=Accion.choices)
    metodo = models.CharField(max_length=7)
    ruta = models.CharField(max_length=255)
    paciente = models.ForeignKey(
        Patient, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    ip = models.GenericIPAddressField(null=True, blank=True)
    estado_http = models.PositiveSmallIntegerField()
    creado_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "audit_log"
        verbose_name = "Registro de auditoría"
        verbose_name_plural = "Registros de auditoría"
        ordering = ["-creado_en"]

    def __str__(self):
        return f"{self.creado_en:%Y-%m-%d %H:%M} {self.usuario_id} {self.accion} {self.ruta}"
