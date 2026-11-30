from django.contrib.auth import get_user_model
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

User = get_user_model()


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    username_field = User.USERNAME_FIELD


class CustomTokenObtainPairView(TokenObtainPairView):
    """Inicio de sesión con correo y contraseña. Devuelve access y refresh."""

    serializer_class = CustomTokenObtainPairSerializer
    throttle_scope = "login"
