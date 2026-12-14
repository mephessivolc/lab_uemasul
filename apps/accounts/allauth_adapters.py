"""Integração com o django-allauth, usado apenas para o login com Google.

Regras (seção 4.2):
- somente contas do domínio institucional, com e-mail verificado pelo Google;
- se já existe cadastro ativo com o mesmo e-mail, a conta Google é ligada a
  ele automaticamente;
- sem cadastro, o primeiro acesso abre o formulário para completar CPF e
  telefone (o cadastro segue as regras do autocadastro).
"""

from allauth.account.adapter import DefaultAccountAdapter
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.conf import settings
from django.shortcuts import render
from django.urls import reverse

from .models import User


def _denied(request, reason, status=403):
    return ImmediateHttpResponse(
        render(request, "accounts/google_denied.html", {"reason": reason}, status=status)
    )


def google_email(sociallogin) -> str:
    data = sociallogin.account.extra_data or {}
    email = data.get("email")
    if not email and sociallogin.email_addresses:
        email = sociallogin.email_addresses[0].email
    return (email or "").strip().lower()


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        return True

    def send_notification_mail(self, *args, **kwargs):
        # Os e-mails do sistema são enviados pela camada de notificações própria.
        return None

    def respond_user_inactive(self, request, user):
        return render(
            request,
            "accounts/google_denied.html",
            {"reason": "inactive"},
            status=403,
        )


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def pre_social_login(self, request, sociallogin):
        data = sociallogin.account.extra_data or {}
        email = google_email(sociallogin)
        domain = settings.GOOGLE_ALLOWED_DOMAIN
        verified = data.get("email_verified", True) is not False

        if not email.endswith("@" + domain) or data.get("hd", domain).lower() != domain:
            raise _denied(request, "domain")
        if not verified:
            raise _denied(request, "unverified")

        if sociallogin.is_existing:
            return  # conta já ligada: o allauth trata usuário inativo (respond_user_inactive)

        if request.user.is_authenticated:
            return  # ligação manual a partir do perfil (process="connect")

        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            return  # primeiro acesso: segue para o formulário de cadastro
        if not user.is_active:
            raise _denied(request, "inactive")
        sociallogin.connect(request, user)

    def get_connect_redirect_url(self, request, socialaccount):
        return reverse("accounts:profile")

    def send_notification_mail(self, *args, **kwargs):
        return None

    def populate_user(self, request, sociallogin, data):
        user = super().populate_user(request, sociallogin, data)
        name = data.get("name") or " ".join(
            part for part in (data.get("first_name"), data.get("last_name")) if part
        )
        user.full_name = (name or "").strip()
        return user
