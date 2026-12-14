"""Login por e-mail ou CPF (seção 4.2)."""

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import PermissionDenied

from . import lockout, login_policies
from .validators import is_valid_cpf, only_digits

UserModel = get_user_model()


def find_user(identifier: str):
    """Localiza o usuário pelo e-mail (sem diferenciar maiúsculas) ou pelo CPF
    (com ou sem pontuação). Qualquer outra coisa não identifica ninguém."""
    value = (identifier or "").strip()
    if "@" in value:
        return UserModel.objects.filter(email__iexact=value).first()
    if value and set(value) <= set("0123456789.-") and is_valid_cpf(value):
        return UserModel.objects.filter(cpf=only_digits(value)).first()
    return None


class IdentifierBackend(ModelBackend):
    """Autenticação com bloqueio por tentativas, válida para todo login do sistema
    (inclusive o do painel administrativo)."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        identifier = username if username is not None else kwargs.get(UserModel.USERNAME_FIELD)
        if identifier is None or password is None:
            return None

        ip = lockout.client_ip(request)
        if lockout.locked_until(identifier, ip):
            # Interrompe a autenticação sem consultar senha (e sem registrar nova falha).
            raise PermissionDenied

        user = find_user(identifier)
        if user is None:
            # Executa o hash mesmo assim, para não revelar pela demora se a conta existe.
            UserModel().set_password(password)
            lockout.record_attempt(identifier, ip, succeeded=False)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            if login_policies.requires_google(user):
                # Senha correta, mas o papel exige o Google institucional (seção 4.2).
                if request is not None:
                    request.login_blocked_reason = "google_required"
                return None
            lockout.record_attempt(identifier, ip, succeeded=True)
            return user

        lockout.record_attempt(identifier, ip, succeeded=False)
        return None
