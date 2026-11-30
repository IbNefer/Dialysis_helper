"""Registra en la auditoría cada lectura o cambio de la ficha de un paciente."""

import re

from .models import AuditLog

# Rutas de ficha: /api/clinical/patients/<uuid>/... y /api/clinical/reports/patients/<uuid>/...
PATIENT_PATH = re.compile(
    r"^/api/clinical/(?:reports/)?patients/(?P<pk>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-"
    r"[0-9a-f]{4}-[0-9a-f]{12})(?:/|$)"
)
ALERT_PATH = re.compile(r"^/api/clinical/alerts/(?P<pk>[0-9a-f-]{36})/")
ACTIONS = {
    "GET": AuditLog.Accion.LECTURA,
    "POST": AuditLog.Accion.CREACION,
    "PUT": AuditLog.Accion.CAMBIO,
    "PATCH": AuditLog.Accion.CAMBIO,
    "DELETE": AuditLog.Accion.ELIMINACION,
}


def client_ip(request) -> str | None:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    return (
        forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR")
    ) or None


class AuditMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            self._log(request, response)
        except Exception:  # noqa: BLE001 - la auditoría nunca debe tumbar la respuesta
            pass
        return response

    def _log(self, request, response):
        action = ACTIONS.get(request.method)
        user = getattr(request, "user", None)
        # DRF autentica dentro de la vista y deja el usuario en la petición original.
        if action is None or response.status_code >= 400 or not (user and user.is_authenticated):
            return
        patient_id = None
        if match := PATIENT_PATH.match(request.path):
            patient_id = match["pk"]
        elif (match := ALERT_PATH.match(request.path)) and request.method != "GET":
            from apps.clinical.models import Alert

            patient_id = (
                Alert.objects.filter(pk=match["pk"]).values_list("paciente_id", flat=True).first()
            )
        if patient_id is None:
            return
        AuditLog.objects.create(
            usuario=user,
            accion=action,
            metodo=request.method,
            ruta=request.path[:255],
            paciente_id=patient_id,
            ip=client_ip(request),
            estado_http=response.status_code,
        )
