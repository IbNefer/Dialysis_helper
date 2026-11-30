import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models


class Role(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    codigo = models.CharField(max_length=30, unique=True)

    nombre = models.CharField(max_length=50)

    descripcion = models.TextField(blank=True, null=True)  # noqa: DJ001 (esquema existente)

    activo = models.BooleanField(default=True)

    class Meta:
        db_table = "accounts_role"
        verbose_name = "Rol"
        verbose_name_plural = "Roles"

    def __str__(self):
        return self.nombre


class UserManager(BaseUserManager):
    def create_user(self, correo, password=None, **extra_fields):

        if not correo:
            raise ValueError("El correo es obligatorio")

        if not password:
            raise ValueError("La contraseña es obligatoria")

        correo = self.normalize_email(correo)

        rol = extra_fields.get("rol")

        if rol is None:
            rol = Role.objects.get(codigo="paciente")
            extra_fields["rol"] = rol

        elif isinstance(rol, str):
            extra_fields["rol"] = Role.objects.get(codigo=rol)

        user = self.model(correo=correo, **extra_fields)

        user.set_password(password)
        user.save(using=self._db)

        return user

    def create_superuser(self, correo, password=None, **extra_fields):

        extra_fields.setdefault("rol", Role.objects.get(codigo="administrador"))

        extra_fields.setdefault("activo", True)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("El superusuario debe tener is_staff=True")

        if extra_fields.get("is_superuser") is not True:
            raise ValueError("El superusuario debe tener is_superuser=True")

        return self.create_user(correo, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    correo = models.EmailField(unique=True, max_length=254)

    password = models.CharField(max_length=128, db_column="clave_hash")

    rol = models.ForeignKey(
        Role, on_delete=models.PROTECT, related_name="usuarios", db_column="rol_id"
    )

    nombre = models.CharField(max_length=150)

    telefono = models.CharField(max_length=20, blank=True)

    activo = models.BooleanField(default=True)

    mfa_activo = models.BooleanField(default=False)

    # Secreto TOTP (base32). Solo lo usan doctores y administradores.
    mfa_secreto = models.CharField(max_length=64, blank=True)

    # Último paso de 30 s aceptado: impide reutilizar el mismo código.
    mfa_ultimo_paso = models.BigIntegerField(null=True, blank=True)

    is_staff = models.BooleanField(default=False)

    objects = UserManager()

    USERNAME_FIELD = "correo"
    REQUIRED_FIELDS = ["nombre"]

    class Meta:
        db_table = "accounts_user"
        verbose_name = "Usuario"
        verbose_name_plural = "Usuarios"

    @property
    def is_active(self):
        return self.activo

    def __str__(self):
        return self.correo


class Doctor(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    usuario = models.OneToOneField(User, on_delete=models.CASCADE, related_name="perfil_doctor")

    especialidad = models.CharField(max_length=150, blank=True)

    centro = models.CharField(max_length=150, blank=True)

    class Meta:
        db_table = "accounts_doctor"
        verbose_name = "Doctor"
        verbose_name_plural = "Doctores"

    def __str__(self):
        return f"Doctor: {self.usuario.nombre}"


class Patient(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    usuario = models.OneToOneField(User, on_delete=models.CASCADE, related_name="perfil_paciente")

    doctor = models.ForeignKey(
        Doctor, on_delete=models.SET_NULL, related_name="pacientes", null=True, blank=True
    )

    fecha_nacimiento = models.DateField(null=True, blank=True)

    class Sexo(models.TextChoices):
        FEMENINO = "F", "Femenino"
        MASCULINO = "M", "Masculino"
        OTRO = "O", "Otro"

    sexo = models.CharField(max_length=1, choices=Sexo.choices, blank=True)

    fecha_inicio_dialisis = models.DateField(null=True, blank=True)

    activo = models.BooleanField(default=True)

    class Meta:
        db_table = "accounts_patient"
        verbose_name = "Paciente"
        verbose_name_plural = "Pacientes"

    def __str__(self):
        return f"Paciente: {self.usuario.nombre}"


class PatientCaregiver(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    paciente = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="cuidadores")

    cuidador = models.ForeignKey(User, on_delete=models.PROTECT, related_name="pacientes_asignados")

    relacion = models.CharField(max_length=50)

    activo = models.BooleanField(default=True)

    fecha_inicio = models.DateField()

    fecha_fin = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "accounts_patient_caregiver"
        verbose_name = "Relación paciente-cuidador"
        verbose_name_plural = "Relaciones paciente-cuidador"
        constraints = [
            models.UniqueConstraint(
                fields=["paciente", "cuidador"], name="unique_patient_caregiver"
            )
        ]

    def __str__(self):
        return f"{self.cuidador} - {self.paciente}"


class Invitation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    correo = models.EmailField(max_length=254)

    # Datos que el doctor deja cargados para que la persona solo confirme al activar.
    nombre = models.CharField(max_length=150, blank=True)

    # Solo para invitaciones de cuidador: a qué paciente cuidará y con qué relación.
    paciente = models.ForeignKey(
        Patient,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="invitaciones_cuidador",
    )

    relacion = models.CharField(max_length=50, blank=True)

    rol_destino = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="invitaciones")

    codigo_hash = models.CharField(max_length=255, unique=True)

    creada_por = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="invitaciones_creadas"
    )

    usada_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invitaciones_utilizadas",
    )

    expira_en = models.DateTimeField()

    usada_en = models.DateTimeField(null=True, blank=True)

    revocada_en = models.DateTimeField(null=True, blank=True)

    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "accounts_invitation"
        verbose_name = "Invitación"
        verbose_name_plural = "Invitaciones"
        ordering = ["-creada_en"]

    def __str__(self):
        return f"{self.correo} - {self.rol_destino}"

    @property
    def estado(self):
        from django.utils import timezone

        if self.usada_en:
            return "usada"
        if self.revocada_en:
            return "revocada"
        if self.expira_en <= timezone.now():
            return "vencida"
        return "pendiente"


class Consent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    paciente = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="consentimientos")

    aceptado_por = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="consentimientos_aceptados"
    )

    version_texto = models.CharField(max_length=50)

    aceptado_en = models.DateTimeField()

    retirado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "accounts_consent"
        verbose_name = "Consentimiento"
        verbose_name_plural = "Consentimientos"
        ordering = ["-aceptado_en"]

    def __str__(self):
        return f"Consentimiento de {self.paciente}"


class OtpChallenge(models.Model):
    """Paso intermedio del inicio de sesión del equipo de salud (contraseña ya verificada).

    El cliente solo conoce el token en claro; aquí se guarda su hash. Si el usuario aún no
    configuró su app de autenticación, `secreto_pendiente` guarda el secreto propuesto hasta
    que confirme el primer código.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    usuario = models.ForeignKey(User, on_delete=models.CASCADE, related_name="retos_mfa")
    token_hash = models.CharField(max_length=64, unique=True)
    secreto_pendiente = models.CharField(max_length=64, blank=True)
    intentos = models.PositiveSmallIntegerField(default=0)
    creado_en = models.DateTimeField(auto_now_add=True)
    expira_en = models.DateTimeField()
    usado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "accounts_otp_challenge"
        verbose_name = "Reto de segundo factor"
        verbose_name_plural = "Retos de segundo factor"

    def __str__(self):
        return f"Reto MFA de {self.usuario}"
