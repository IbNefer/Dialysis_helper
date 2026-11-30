from django.utils import timezone
from rest_framework import serializers

from .models import Role, User, Doctor, Patient, Invitation

class RoleSerializer(serializers.ModelSerializer):

    class Meta:
        model = Role
        fields = [
            "id",
            "codigo",
            "nombre",
            "descripcion",
            "activo",
        ]


class DoctorProfileSerializer(serializers.ModelSerializer):

    class Meta:
        model = Doctor
        fields = [
            "id",
            "especialidad",
            "centro",
        ]


class PatientProfileSerializer(serializers.ModelSerializer):

    doctor = DoctorProfileSerializer(read_only=True)

    class Meta:
        model = Patient
        fields = [
            "id",
            "fecha_nacimiento",
            "activo",
            "doctor",
        ]



class UserMeSerializer(serializers.ModelSerializer):

    rol = RoleSerializer(read_only=True)

    perfil_doctor = serializers.SerializerMethodField()

    perfil_paciente = serializers.SerializerMethodField()

    class Meta:
        model = User

        fields = [
            "id",
            "correo",
            "nombre",
            "telefono",
            "rol",
            "activo",
            "mfa_activo",
            "perfil_doctor",
            "perfil_paciente",
        ]

        read_only_fields = [
            "id",
            "correo",
            "rol",
            "activo",
            "mfa_activo",
            "perfil_doctor",
            "perfil_paciente",
        ]

    def validate_nombre(self, value):

        if not value.strip():
            raise serializers.ValidationError(
                "El nombre no puede estar vacío."
            )

        return value.strip()

    def validate(self, attrs):

        campos_permitidos = {
            "nombre",
            "telefono",
        }

        campos_recibidos = set(self.initial_data.keys())

        campos_no_permitidos = campos_recibidos - campos_permitidos

        if campos_no_permitidos:
            raise serializers.ValidationError({
                campo: "No tienes permiso para modificar este campo."
                for campo in campos_no_permitidos
            })

        return attrs

    def get_perfil_doctor(self, obj):

        try:
            return DoctorProfileSerializer(
                obj.perfil_doctor
            ).data

        except Doctor.DoesNotExist:
            return None

    def get_perfil_paciente(self, obj):

        try:
            return PatientProfileSerializer(
                obj.perfil_paciente
            ).data

        except Patient.DoesNotExist:
            return None



class InvitationCreateSerializer(serializers.ModelSerializer):

    rol_destino = serializers.SlugRelatedField(
        slug_field="codigo",
        queryset=Role.objects.filter(activo=True)
    )

    class Meta:
        model = Invitation
        fields = [
            "id",
            "correo",
            "rol_destino",
            "expira_en",
        ]
        read_only_fields = [
        "id",
        "expira_en",
        ]

    def validate_correo(self, value):
        value = value.strip().lower()

        if User.objects.filter(correo__iexact=value).exists():
            raise serializers.ValidationError(
                "Ya existe una cuenta registrada con este correo."
            )

        if Invitation.objects.filter(
            correo__iexact=value,
            usada_en__isnull=True,
            expira_en__gt=timezone.now()
        ).exists():
            raise serializers.ValidationError(
                "Ya existe una invitación pendiente para este correo."
            )

        return value

    def validate_rol_destino(self, rol):
        user = self.context["request"].user

        if user.rol.codigo == "administrador":
            if rol.codigo not in ["doctor", "paciente", "cuidador"]:
               raise serializers.ValidationError(
                    "El administrador solo puede invitar doctores, pacientes y cuidadores."
                )
            return rol

        if user.rol.codigo == "doctor":
            if rol.codigo not in ["paciente", "cuidador"]:
                raise serializers.ValidationError(
                    "Los doctores solo pueden invitar pacientes y cuidadores."
                )
            return rol

        raise serializers.ValidationError(
            "No tienes permiso para invitar usuarios."
        )


class InvitationValidateSerializer(serializers.Serializer):

    codigo = serializers.CharField(
        write_only=True,
        trim_whitespace=True
    )


class RegisterSerializer(serializers.Serializer):

    codigo = serializers.CharField(
        write_only=True,
        trim_whitespace=True
    )

    nombre = serializers.CharField(
        max_length=150
    )

    password = serializers.CharField(
        write_only=True,
        min_length=8
    )

    telefono = serializers.CharField(
        max_length=20,
        required=False,
        allow_blank=True
    )

    # Datos opcionales del perfil de paciente
    fecha_nacimiento = serializers.DateField(
        required=False,
        allow_null=True
    )

    # Datos requeridos si el rol de la invitación es doctor
    especialidad = serializers.CharField(
        max_length=150,
        required=False
    )

    centro = serializers.CharField(
        max_length=150,
        required=False
    )

    def validate_nombre(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "El nombre es obligatorio."
            )

        return value


    def validate_fecha_nacimiento(self, value):

        if value and value > timezone.localdate():
            raise serializers.ValidationError(
                "La fecha de nacimiento no puede ser futura."
            )

        return value

    def validate_especialidad(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "La especialidad no puede estar vacía."
            )

        return value

    def validate_centro(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "El centro no puede estar vacío."
            )

        return value

class LogoutSerializer(serializers.Serializer):

    refresh = serializers.CharField(
        write_only=True,
        required=True
    )
