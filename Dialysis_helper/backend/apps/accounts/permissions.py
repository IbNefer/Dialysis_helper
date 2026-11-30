"""Roles del sistema y permisos por rol.

Los códigos coinciden con los roles que crea la migración 0002 de accounts.
"""

from rest_framework.permissions import BasePermission

ADMIN = "administrador"
DOCTOR = "doctor"
PACIENTE = "paciente"
CUIDADOR = "cuidador"


def role_of(user) -> str | None:
    """Código del rol del usuario, o None si no hay sesión."""
    if not user or not user.is_authenticated:
        return None
    if user.is_superuser:
        return ADMIN
    rol = getattr(user, "rol", None)
    return getattr(rol, "codigo", None)


class HasRole(BasePermission):
    roles: tuple[str, ...] = ()
    message = "Tu rol no tiene permiso para esta acción."

    def has_permission(self, request, view):
        return role_of(request.user) in self.roles


class IsAdmin(HasRole):
    roles = (ADMIN,)


class IsDoctorOrAdmin(HasRole):
    roles = (DOCTOR, ADMIN)


class IsPatientOrCaregiver(HasRole):
    roles = (PACIENTE, CUIDADOR)
