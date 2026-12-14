"""Usuário do sistema e perfil complementar (especificação, seção 4)."""

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel
from apps.organization.models import Role

from .managers import UserManager
from .validators import (
    format_cpf,
    format_phone,
    mask_cpf,
    only_digits,
    validate_cpf,
    validate_phone,
)


class User(AbstractBaseUser, PermissionsMixin):
    """Usuário com os dados principais obrigatórios.

    Todo usuário é "usuário comum" por padrão; papéis são atribuições por
    escopo (app organization, etapa 3). Usuários nunca são apagados.
    """

    full_name = models.CharField("nome completo", max_length=255)
    nickname = models.CharField(
        "apelido",
        max_length=60,
        blank=True,
        help_text="Como prefere ser chamado no sistema (opcional). Vazio = primeiro nome.",
    )
    cpf = models.CharField(
        "CPF",
        max_length=11,
        unique=True,
        validators=[validate_cpf],
        help_text="Armazenado apenas com números.",
        error_messages={"unique": "Já existe um cadastro com este CPF."},
    )
    email = models.EmailField(
        "e-mail",
        unique=True,
        error_messages={"unique": "Já existe um cadastro com este e-mail."},
    )
    phone = models.CharField("celular (WhatsApp)", max_length=11, validators=[validate_phone])

    # Confirmação do cadastro (seção 4.3).
    is_confirmed = models.BooleanField("cadastro confirmado", default=False)
    confirmed_at = models.DateTimeField("confirmado em", null=True, blank=True)
    confirmed_by = models.ForeignKey(
        "self",
        verbose_name="confirmado por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    terms_accepted_at = models.DateTimeField(
        "termo de uso aceito em",
        null=True,
        blank=True,
        help_text="Registrado no autocadastro (seção 15, LGPD).",
    )

    is_active = models.BooleanField(
        "ativo",
        default=True,
        help_text="Desmarque para inativar o usuário. Usuários nunca são apagados.",
    )
    is_staff = models.BooleanField(
        "acesso ao painel administrativo",
        default=False,
        help_text="Permite entrar no painel administrativo do Django.",
    )
    date_joined = models.DateTimeField("cadastrado em", default=timezone.now)

    objects = UserManager()

    # O e-mail identifica o cadastro (login por e-mail ou CPF; seção 4.2).
    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name", "cpf", "phone"]

    class Meta:
        verbose_name = "usuário"
        verbose_name_plural = "usuários"
        ordering = ["full_name"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(cpf__regex=r"^\d{11}$"),
                name="accounts_user_cpf_digits",
                violation_error_message="O CPF deve conter exatamente 11 dígitos.",
            ),
            models.CheckConstraint(
                condition=models.Q(phone__regex=r"^\d{10,11}$"),
                name="accounts_user_phone_digits",
                violation_error_message="O telefone deve conter 10 ou 11 dígitos.",
            ),
        ]

    def __str__(self):
        return f"{self.full_name} ({self.email})"

    def clean(self):
        super().clean()
        self.email = self.__class__.objects.normalize_email(self.email).lower()
        self.cpf = only_digits(self.cpf)
        self.phone = only_digits(self.phone)

    def delete(self, *args, **kwargs):
        raise PermissionError("Usuários não podem ser apagados. Inative o cadastro.")

    # Exibição -------------------------------------------------------------
    def get_full_name(self):
        return self.full_name

    def get_short_name(self):
        """Apelido, ou o primeiro nome (exibição interna e saudações)."""
        if self.nickname:
            return self.nickname
        return self.full_name.split(" ", 1)[0] if self.full_name else self.email

    @property
    def cpf_formatted(self):
        return format_cpf(self.cpf)

    @property
    def cpf_masked(self):
        return mask_cpf(self.cpf)

    @property
    def phone_formatted(self):
        return format_phone(self.phone)


class Profile(TimeStampedModel):
    """Dados complementares e opcionais do usuário (relação 1-para-1)."""

    user = models.OneToOneField(
        User, verbose_name="usuário", on_delete=models.PROTECT, related_name="profile"
    )
    academic_number = models.CharField("número acadêmico", max_length=50, blank=True)
    workplace = models.CharField("local de trabalho", max_length=255, blank=True)

    class Meta:
        verbose_name = "perfil"
        verbose_name_plural = "perfis"

    def __str__(self):
        return f"Perfil de {self.user.full_name}"


class LoginAttempt(models.Model):
    """Tentativa de login, usada para o bloqueio temporário por excesso de erros.

    Guardada no banco (e não em cache) para funcionar com vários processos do
    servidor e servir de registro para auditoria.
    """

    identifier = models.CharField("identificação informada", max_length=255, db_index=True)
    ip_address = models.GenericIPAddressField("endereço IP", null=True, blank=True)
    succeeded = models.BooleanField("sucesso", default=False)
    created_at = models.DateTimeField("em", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "tentativa de login"
        verbose_name_plural = "tentativas de login"
        ordering = ["-created_at"]

    def __str__(self):
        result = "sucesso" if self.succeeded else "falha"
        return f"{self.identifier} — {result} em {self.created_at:%d/%m/%Y %H:%M}"


# ---------------------------------------------------------------------------
# Políticas de acesso por papel e verificação em duas etapas (seção 4.2)
# ---------------------------------------------------------------------------
class LoginPolicy(TimeStampedModel):
    """Exigências de login para quem exerce um papel (configuradas pelo ADM).

    Todas começam desativadas. Bolsistas de centro e de curso podem ser
    externos à universidade, por isso nunca podem ser obrigados a usar o
    Google institucional.
    """

    NO_GOOGLE_ROLES = ("CENTER_ASSISTANT", "COURSE_ASSISTANT")

    role = models.CharField("papel", max_length=32, unique=True, choices=Role.choices)
    require_google = models.BooleanField(
        "exigir login com Google institucional",
        default=False,
        help_text="Quem tem este papel não consegue entrar com senha; só pelo Google.",
    )
    require_two_factor = models.BooleanField(
        "exigir verificação em duas etapas",
        default=False,
        help_text="No login com senha, pede o código do aplicativo autenticador.",
    )

    class Meta:
        verbose_name = "política de login"
        verbose_name_plural = "políticas de login"
        ordering = ["role"]
        constraints = [
            models.CheckConstraint(
                condition=~(
                    models.Q(role__in=("CENTER_ASSISTANT", "COURSE_ASSISTANT"))
                    & models.Q(require_google=True)
                ),
                name="accounts_policy_no_google_for_external_roles",
                violation_error_message=(
                    "Bolsistas de centro e de curso podem ser externos à universidade e "
                    "não podem ser obrigados a usar o Google institucional."
                ),
            ),
        ]

    def __str__(self):
        return f"Política — {self.get_role_display()}"

    def clean(self):
        super().clean()
        if self.require_google and self.role in self.NO_GOOGLE_ROLES:
            from django.core.exceptions import ValidationError

            raise ValidationError(
                {
                    "require_google": (
                        "Bolsistas de centro e de curso podem ser externos à universidade e "
                        "não podem ser obrigados a usar o Google institucional."
                    )
                }
            )

    def delete(self, *args, **kwargs):
        raise PermissionError("Políticas não são apagadas; desative as exigências.")


class TwoFactorDevice(models.Model):
    """Aplicativo autenticador (TOTP) vinculado ao usuário.

    Estados: pendente (criado, aguardando o primeiro código), ativo
    (confirmed_at preenchido) e desativado (disabled_at preenchido). Registros
    desativados permanecem como histórico.
    """

    user = models.ForeignKey(
        User, verbose_name="usuário", on_delete=models.PROTECT, related_name="two_factor_devices"
    )
    secret = models.CharField("segredo", max_length=64)
    created_at = models.DateTimeField("criado em", auto_now_add=True)
    confirmed_at = models.DateTimeField("ativado em", null=True, blank=True)
    disabled_at = models.DateTimeField("desativado em", null=True, blank=True)
    last_used_step = models.BigIntegerField(
        "último intervalo usado",
        null=True,
        blank=True,
        help_text="Impede que o mesmo código seja usado duas vezes.",
    )

    class Meta:
        verbose_name = "verificação em duas etapas"
        verbose_name_plural = "verificações em duas etapas"
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(disabled_at__isnull=True),
                name="accounts_one_current_two_factor_device",
            ),
        ]

    def __str__(self):
        return f"Duas etapas — {self.user.full_name}"

    @property
    def is_active(self):
        return self.confirmed_at is not None and self.disabled_at is None


class RecoveryCode(models.Model):
    """Código de recuperação de uso único (guardado apenas como hash)."""

    device = models.ForeignKey(
        TwoFactorDevice, on_delete=models.PROTECT, related_name="recovery_codes"
    )
    code_hash = models.CharField(max_length=64)
    used_at = models.DateTimeField("usado em", null=True, blank=True)
    revoked_at = models.DateTimeField("revogado em", null=True, blank=True)

    class Meta:
        verbose_name = "código de recuperação"
        verbose_name_plural = "códigos de recuperação"

    def __str__(self):
        status = "usado" if self.used_at else "revogado" if self.revoked_at else "disponível"
        return f"Código de recuperação ({status})"
