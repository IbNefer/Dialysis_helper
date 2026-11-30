from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics

from apps.accounts.permissions import IsAdmin
from apps.clinical.views import DATE_FILTERS, filter_by_dates

from .models import AuditLog
from .serializers import AuditLogSerializer


@extend_schema(
    tags=["auditoria"],
    parameters=[
        OpenApiParameter("usuario", str),
        OpenApiParameter("paciente", str),
        OpenApiParameter("accion", str, description="lectura, creacion, cambio, eliminacion"),
        *DATE_FILTERS,
    ],
)
class AuditLogListView(generics.ListAPIView):
    """Bitácora de accesos y cambios a fichas de pacientes. Solo administradores."""

    serializer_class = AuditLogSerializer
    permission_classes = [IsAdmin]

    def get_queryset(self):
        qs = AuditLog.objects.select_related("usuario", "paciente__usuario")
        params = self.request.query_params
        for field in ("usuario", "paciente", "accion"):
            if value := params.get(field):
                qs = qs.filter(**{f"{field}_id" if field != "accion" else field: value})
        return filter_by_dates(qs, params, field="creado_en")
