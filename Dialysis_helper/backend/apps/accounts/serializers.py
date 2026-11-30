from django.conf import settings as django_settings
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Consent, Doctor, Invitation, Patient, Role, User
from .permissions import ADMIN, CUIDADOR, DOCTOR, PACIENTE, role_of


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
            raise serializers.ValidationError("El nombre no puede estar vacío.")

        return value.strip()

    @extend_schema_field(DoctorProfileSerializer(allow_null=True))
    def get_perfil_doctor(self, obj):

        try:
            return DoctorProfileSerializer(obj.perfil_doctor).data

        except Doctor.DoesNotExist:
            return None

    @extend_schema_field(PatientProfileSerializer(allow_null=True))
    def get_perfil_paciente(self, obj):

        try:
            return PatientProfileSerializer(obj.perfil_paciente).data

        except Patient.DoesNotExist:
            return None


# --- Invitaciones ----------------------------------------------------------------------------


class InvitationSerializer(serializers.ModelSerializer):
    rol_destino = serializers.SlugRelatedField(
        slug_field="codigo", queryset=Role.objects.filter(activo=True)
    )
    paciente = serializers.PrimaryKeyRelatedField(
        queryset=Patient.objects.all(), required=False, allow_null=True
    )
    paciente_nombre = serializers.CharField(source="paciente.usuario.nombre", read_only=True)
    creada_por_nombre = serializers.CharField(source="creada_por.nombre", read_only=True)
    estado = serializers.CharField(read_only=True)

    class Meta:
        model = Invitation
        fields = [
            "id",
            "correo",
            "nombre",
            "rol_destino",
            "paciente",
            "paciente_nombre",
            "relacion",
            "estado",
            "creada_por_nombre",
            "creada_en",
            "expira_en",
            "usada_en",
            "revocada_en",
        ]
        read_only_fields = ["expira_en", "usada_en", "revocada_en", "creada_en"]

    def validate(self, attrs):
        user = self.context["request"].user
        creator_role = role_of(user)
        target = attrs["rol_destino"].codigo
        patient = attrs.get("paciente")

        allowed = {
            DOCTOR: {PACIENTE, CUIDADOR},
            ADMIN: {DOCTOR, PACIENTE, CUIDADOR},
        }.get(creator_role, set())
        if target not in allowed:
            raise serializers.ValidationError(
                {"rol_destino": "Tu rol no puede invitar a este tipo de cuenta."}
            )

        if target == CUIDADOR:
            if patient is None:
                raise serializers.ValidationError(
                    {"paciente": "Indica a qué paciente cuidará esta persona."}
                )
            if creator_role == DOCTOR and patient.doctor_id != getattr(
                getattr(user, "perfil_doctor", None), "id", None
            ):
                raise serializers.ValidationError(
                    {"paciente": "Solo puedes invitar cuidadores para tus pacientes."}
                )
        elif patient is not None:
            raise serializers.ValidationError(
                {"paciente": "Solo las invitaciones de cuidador llevan paciente."}
            )

        if target == PACIENTE and creator_role == DOCTOR and not hasattr(user, "perfil_doctor"):
            raise serializers.ValidationError(
                "Tu usuario no tiene perfil de doctor. Pide a un administrador que lo cree."
            )

        if User.objects.filter(correo__iexact=attrs["correo"]).exists():
            raise serializers.ValidationError({"correo": "Ya existe una cuenta con este correo."})
        return attrs


class InvitationCreatedSerializer(InvitationSerializer):
    codigo = serializers.CharField(read_only=True, help_text="Solo se muestra una vez.")

    class Meta(InvitationSerializer.Meta):
        fields = [*InvitationSerializer.Meta.fields, "codigo"]


class InvitationCodeSerializer(serializers.Serializer):
    codigo = serializers.CharField(max_length=20)


class InvitationPreviewSerializer(serializers.Serializer):
    correo = serializers.EmailField()
    nombre = serializers.CharField()
    rol_destino = serializers.CharField()
    invitado_por = serializers.CharField()
    centro = serializers.CharField(allow_blank=True)
    paciente_nombre = serializers.CharField(allow_null=True)
    expira_en = serializers.DateTimeField()


class ActivationSerializer(serializers.Serializer):
    codigo = serializers.CharField(max_length=20)
    nombre = serializers.CharField(max_length=150)
    telefono = serializers.RegexField(r"^[0-9+\-\s()]{0,20}$", required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    fecha_nacimiento = serializers.DateField(required=False, allow_null=True)
    especialidad = serializers.CharField(max_length=150, required=False, allow_blank=True)
    centro = serializers.CharField(max_length=150, required=False, allow_blank=True)

    def validate_nombre(self, value):
        if not value.strip():
            raise serializers.ValidationError("El nombre no puede estar vacío.")
        return value.strip()


class SessionSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()
    user = UserMeSerializer()


# --- Consentimiento --------------------------------------------------------------------------


class ConsentStatusSerializer(serializers.Serializer):
    paciente = serializers.UUIDField()
    version_vigente = serializers.CharField()
    aceptado = serializers.BooleanField()
    aceptado_en = serializers.DateTimeField(allow_null=True)
    aceptado_por = serializers.CharField(allow_null=True)


class ConsentSerializer(serializers.ModelSerializer):
    version = serializers.CharField(source="version_texto")
    paciente = serializers.PrimaryKeyRelatedField(queryset=Patient.objects.all(), required=False)
    aceptado_por_nombre = serializers.CharField(source="aceptado_por.nombre", read_only=True)

    class Meta:
        model = Consent
        fields = [
            "id",
            "paciente",
            "version",
            "aceptado_por_nombre",
            "aceptado_en",
            "retirado_en",
        ]
        read_only_fields = ["aceptado_en", "retirado_en"]

    def validate_version(self, value):
        if value != django_settings.CONSENT_VERSION:
            raise serializers.ValidationError(
                f"La versión vigente del consentimiento es {django_settings.CONSENT_VERSION}."
            )
        return value


class PatientRefSerializer(serializers.Serializer):
    paciente = serializers.UUIDField(required=False)


# --- Administración --------------------------------------------------------------------------


class UserAdminSerializer(serializers.ModelSerializer):
    rol = serializers.SlugRelatedField(slug_field="codigo", queryset=Role.objects.all())

    class Meta:
        model = User
        fields = ["id", "correo", "nombre", "telefono", "rol", "activo", "last_login"]
        read_only_fields = ["id", "correo", "last_login"]


class DoctorListSerializer(serializers.ModelSerializer):
    nombre = serializers.CharField(source="usuario.nombre", read_only=True)
    correo = serializers.CharField(source="usuario.correo", read_only=True)
    pacientes = serializers.IntegerField(
        source="total_pacientes", read_only=True, help_text="Pacientes activos a su cargo."
    )

    class Meta:
        model = Doctor
        fields = ["id", "nombre", "correo", "especialidad", "centro", "pacientes"]


class PasswordChangeSerializer(serializers.Serializer):
    password_actual = serializers.CharField(write_only=True)
    password_nueva = serializers.CharField(write_only=True)

    def validate(self, attrs):
        from django.contrib.auth.password_validation import validate_password

        user = self.context["request"].user
        if not user.check_password(attrs["password_actual"]):
            raise serializers.ValidationError(
                {"password_actual": "La contraseña actual no es correcta."}
            )
        validate_password(attrs["password_nueva"], user=user)
        return attrs
