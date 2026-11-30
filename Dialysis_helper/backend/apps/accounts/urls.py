from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from .authentication import CustomTokenObtainPairView
from .views import (
    ConsentCurrentView,
    ConsentViewSet,
    DoctorListView,
    InvitationActivateView,
    InvitationValidateView,
    InvitationViewSet,
    LogoutView,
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
    path("token/", CustomTokenObtainPairView.as_view(), name="token-obtain-pair"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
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
