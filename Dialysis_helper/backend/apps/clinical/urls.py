from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("patients", views.PatientViewSet, basename="patient")
router.register("alerts", views.AlertViewSet, basename="alert")

# Registros anidados: /api/clinical/patients/<id>/<recurso>/
RECORDS = {
    "exchanges": views.ExchangeViewSet,
    "vitals": views.VitalSignViewSet,
    "fluids": views.FluidIntakeViewSet,
    "symptoms": views.SymptomViewSet,
}

record_patterns = []
for prefix, viewset in RECORDS.items():
    record_patterns += [
        path(
            f"patients/<uuid:patient_pk>/{prefix}/",
            viewset.as_view({"get": "list", "post": "create"}),
            name=f"patient-{prefix}-list",
        ),
        path(
            f"patients/<uuid:patient_pk>/{prefix}/<uuid:pk>/",
            viewset.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}),
            name=f"patient-{prefix}-detail",
        ),
    ]

urlpatterns = [
    path("summary/", views.SummaryView.as_view(), name="clinical-summary"),
    path("summary/records-by-day/", views.RecordsByDayView.as_view(), name="records-by-day"),
    path("me/dashboard/", views.MyDashboardView.as_view(), name="my-dashboard"),
    path("exchanges/", views.ExchangeFeedView.as_view(), name="exchange-feed"),
    path(
        "patients/<uuid:patient_pk>/prescription/",
        views.PrescriptionView.as_view(),
        name="patient-prescription",
    ),
    path(
        "patients/<uuid:patient_pk>/thresholds/",
        views.ThresholdsView.as_view(),
        name="patient-thresholds",
    ),
    path(
        "patients/<uuid:patient_pk>/alert-params/",
        views.AlertParamsView.as_view(),
        name="patient-alert-params",
    ),
    path(
        "patients/<uuid:patient_pk>/alert-params/versions/",
        views.AlertParamsVersionsView.as_view(),
        name="patient-alert-params-versions",
    ),
    *record_patterns,
    path("", include(router.urls)),
]
