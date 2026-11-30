from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .authentication import LoginView, LogoutView, MfaSetupView, RefreshView, VerifyView
from .views import (
    ConsentCurrentView,
    ConsentViewSet,
    DoctorListView,
    InvitationActivateView,
    InvitationValidateView,
    InvitationViewSet,
    MeView,
    PasswordChangeView,
    RoleListView,
    UserAdminViewSet,
)

router = DefaultRouter()
router.register("invitations", InvitationViewSet, basename="invitation")
router.register("consents", ConsentViewSet, basename="consent")
router.register("users", UserAdminViewSet, basename="user")

urlpatterns = [
    # Roles
    path("roles/", RoleListView.as_view(), name="role-list"),
    # Perfil del usuario autenticado
    path("me/", MeView.as_view(), name="user-me"),
    path("me/password/", PasswordChangeView.as_view(), name="user-password"),
    # Autenticación JWT
    path("token/", LoginView.as_view(), name="token-obtain-pair"),
    path("token/verify/", VerifyView.as_view(), name="token-verify"),
    path("token/refresh/", RefreshView.as_view(), name="token-refresh"),
    path("mfa/setup/", MfaSetupView.as_view(), name="mfa-setup"),
    path("logout/", LogoutView.as_view(), name="logout"),
    # Invitaciones públicas (antes del router para que no las tome como detalle)
    path("invitations/validate/", InvitationValidateView.as_view(), name="invitation-validate"),
    path("invitations/activate/", InvitationActivateView.as_view(), name="invitation-activate"),
    # Consentimiento vigente
    path("consents/current/", ConsentCurrentView.as_view(), name="consent-current"),
    # Médicos
    path("doctors/", DoctorListView.as_view(), name="doctor-list"),
    path("", include(router.urls)),
]
