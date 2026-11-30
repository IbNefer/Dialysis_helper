from django.contrib import admin

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("creado_en", "usuario", "accion", "ruta", "estado_http", "ip")
    list_filter = ("accion",)
    search_fields = ("usuario__correo", "ruta")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
