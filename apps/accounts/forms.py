import copy

from allauth.socialaccount.forms import SignupForm as SocialSignupForm
from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
)
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.forms import BootstrapFormMixin, apply_bootstrap_classes

from . import lockout
from .models import Profile, User
from .validators import only_digits, validate_cpf, validate_phone


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    username = forms.CharField(
        label="E-mail ou CPF",
        max_length=255,
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )
    error_messages = {
        "invalid_login": "Dados de acesso incorretos. Verifique a identificação e a senha.",
        "inactive": "Esta conta está inativa.",
        "google_required": (
            "O seu papel no sistema exige entrar com a conta Google institucional. "
            "Use o botão “Entrar com Google”."
        ),
    }

    def get_invalid_login_error(self):
        if getattr(self.request, "login_blocked_reason", None) == "google_required":
            return ValidationError(self.error_messages["google_required"], code="google_required")
        return super().get_invalid_login_error()

    def clean(self):
        identifier = self.cleaned_data.get("username")
        if identifier:
            until = lockout.locked_until(identifier, lockout.client_ip(self.request))
            if until:
                minutes = max(1, int((until - timezone.now()).total_seconds() // 60) + 1)
                raise ValidationError(
                    f"Muitas tentativas sem sucesso. Tente novamente em {minutes} minuto(s) "
                    "ou use “Esqueci minha senha”.",
                    code="locked",
                )
        return super().clean()


class _UserDataForm(BootstrapFormMixin, forms.Form):
    """Campos comuns de cadastro (dados principais + perfil complementar)."""

    full_name = forms.CharField(label="Nome completo", max_length=255)
    cpf = forms.CharField(
        label="CPF",
        max_length=14,
        validators=[validate_cpf],
        help_text="Somente números ou 000.000.000-00.",
    )
    email = forms.EmailField(label="E-mail")
    phone = forms.CharField(
        label="Celular (WhatsApp)",
        max_length=20,
        validators=[validate_phone],
        help_text="Com DDD, ex.: (99) 98888-7777.",
    )
    nickname = forms.CharField(
        label="Apelido (opcional)",
        max_length=60,
        required=False,
        help_text="Como prefere ser chamado no sistema. Se ficar vazio, usamos o primeiro nome.",
    )
    academic_number = forms.CharField(
        label="Número acadêmico (opcional)", max_length=50, required=False
    )
    workplace = forms.CharField(
        label="Local de trabalho (opcional)", max_length=255, required=False
    )

    def clean_cpf(self):
        return only_digits(self.cleaned_data["cpf"])

    def clean_phone(self):
        return only_digits(self.cleaned_data["phone"])

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def apply_service_errors(self, error: ValidationError):
        """Mostra nos campos os erros de disponibilidade vindos do serviço."""
        if hasattr(error, "error_dict"):
            for field, messages in error.message_dict.items():
                for message in messages:
                    self.add_error(field if field in self.fields else None, message)
        else:
            self.add_error(None, error)


class SignUpForm(_UserDataForm):
    password1 = forms.CharField(
        label="Senha",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text=password_validation.password_validators_help_text_html(),
    )
    password2 = forms.CharField(
        label="Confirme a senha",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    accept_terms = forms.BooleanField(
        label="Li e aceito o termo de uso",
        error_messages={"required": "É preciso aceitar o termo de uso para se cadastrar."},
    )

    def clean(self):
        data = super().clean()
        password1, password2 = data.get("password1"), data.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "As senhas não coincidem.")
        elif password1:
            candidate = User(email=data.get("email", ""), full_name=data.get("full_name", ""))
            try:
                password_validation.validate_password(password1, candidate)
            except ValidationError as error:
                self.add_error("password1", error)
        return data


class StaffRegisterUserForm(_UserDataForm):
    """Cadastro feito por professor, bolsista de laboratório ou ADM."""


class ProfileForm(_UserDataForm):
    """Edição do próprio cadastro. O CPF é exibido, mas não pode ser alterado."""

    def __init__(self, *args, user, **kwargs):
        profile = Profile.objects.filter(user=user).first()
        initial = {
            "full_name": user.full_name,
            "cpf": user.cpf_formatted,
            "email": user.email,
            "phone": user.phone_formatted,
            "nickname": user.nickname,
            "academic_number": profile.academic_number if profile else "",
            "workplace": profile.workplace if profile else "",
        }
        kwargs["initial"] = {**initial, **(kwargs.get("initial") or {})}
        super().__init__(*args, **kwargs)
        self.fields["cpf"].disabled = True
        self.fields["cpf"].validators = []
        self.fields["cpf"].help_text = "Para corrigir o CPF, procure a administração do sistema."


class AccountPasswordChangeForm(BootstrapFormMixin, PasswordChangeForm):
    pass


class AccountSetPasswordForm(BootstrapFormMixin, SetPasswordForm):
    pass


class AccountPasswordResetForm(BootstrapFormMixin, PasswordResetForm):
    """Também atende quem ainda não definiu senha (cadastrados pela equipe)."""

    def get_users(self, email):
        return User.objects.filter(email__iexact=email.strip(), is_active=True)

    def send_mail(
        self,
        subject_template_name,
        email_template_name,
        context,
        from_email,
        to_email,
        html_email_template_name=None,
    ):
        """Envia pela camada de notificações: registrado e em segundo plano."""
        from django.template import loader

        from apps.notifications.services import send_rendered

        subject = "".join(loader.render_to_string(subject_template_name, context).splitlines())
        body = loader.render_to_string(email_template_name, context)
        send_rendered("account.password_reset", context["user"], subject, body)


class TwoFactorCodeForm(BootstrapFormMixin, forms.Form):
    code = forms.CharField(
        label="Código",
        max_length=20,
        widget=forms.TextInput(
            attrs={"autocomplete": "one-time-code", "inputmode": "numeric", "autofocus": True}
        ),
        help_text="Código de 6 dígitos do aplicativo autenticador ou um código de recuperação.",
    )


class TwoFactorSetupForm(BootstrapFormMixin, forms.Form):
    code = forms.CharField(
        label="Código gerado pelo aplicativo",
        max_length=6,
        widget=forms.TextInput(
            attrs={"autocomplete": "one-time-code", "inputmode": "numeric", "autofocus": True}
        ),
    )


# ---------------------------------------------------------------------------
# Primeiro acesso pelo Google (formulário usado pelo allauth)
# ---------------------------------------------------------------------------
class GoogleSignupForm(SocialSignupForm):
    """Completa o cadastro de quem entrou pela primeira vez com o Google.

    O e-mail vem do Google e não pode ser alterado. Os demais dados seguem as
    mesmas regras do autocadastro (seção 4.3).
    """

    EXTRA = ("full_name", "cpf", "phone", "nickname", "academic_number", "workplace")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.EXTRA:
            self.fields[name] = copy.deepcopy(_UserDataForm.base_fields[name])
        self.fields["accept_terms"] = copy.deepcopy(SignUpForm.base_fields["accept_terms"])
        self.fields["email"].disabled = True
        self.fields["email"].label = "E-mail institucional"
        self.initial.setdefault("full_name", getattr(self.sociallogin.user, "full_name", ""))
        self.order_fields(
            ["full_name", "email", "cpf", "phone", "nickname", "academic_number", "workplace"]
        )
        apply_bootstrap_classes(self.fields)

    def clean_cpf(self):
        return only_digits(self.cleaned_data["cpf"])

    def clean_phone(self):
        return only_digits(self.cleaned_data["phone"])

    def clean(self):
        from . import services

        data = super().clean()
        if all(data.get(k) for k in ("cpf", "email")):
            inactive = User.objects.filter(cpf=data["cpf"], is_active=False).first()
            try:
                services.check_availability(cpf=data["cpf"], email=data["email"], ignore=inactive)
            except ValidationError as error:
                for field, messages in error.message_dict.items():
                    for message in messages:
                        self.add_error(field, message)
        return data

    def save(self, request):
        from . import services

        data = self.cleaned_data
        user = services.register_self(
            password=None,
            full_name=data["full_name"],
            cpf=data["cpf"],
            email=data["email"],
            phone=data["phone"],
            nickname=data.get("nickname", ""),
            academic_number=data.get("academic_number", ""),
            workplace=data.get("workplace", ""),
        )
        self.sociallogin.user = user
        self.sociallogin.save(request)
        return user
