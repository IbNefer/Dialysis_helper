from rest_framework import serializers

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    usuario_nombre = serializers.CharField(source="usuario.nombre", read_only=True, default=None)
    paciente_nombre = serializers.CharField(
        source="paciente.usuario.nombre", read_only=True, default=None
    )

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "usuario",
            "usuario_nombre",
            "accion",
            "metodo",
            "ruta",
            "paciente",
            "paciente_nombre",
            "ip",
            "estado_http",
            "creado_en",
        ]
        read_only_fields = fields
