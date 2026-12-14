"""E-mails do cadastro, enviados pela camada de notificações (com registro)."""

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


def set_password_url(request, user) -> str:
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    path = reverse("accounts:password_reset_confirm", kwargs={"uidb64": uid, "token": token})
    return request.build_absolute_uri(path)


def send_welcome_email(request, user, created_by) -> None:
    """Enviado a quem foi cadastrado pela equipe, com o link para definir a senha."""
    context = {
        "user": user,
        "created_by": created_by,
        "set_password_url": set_password_url(request, user),
        "login_url": request.build_absolute_uri(reverse("accounts:login")),
        "valid_days": settings.PASSWORD_RESET_TIMEOUT // 86400,
        "site_name": settings.SITE_NAME,
    }
    from apps.notifications.services import send_rendered

    subject = render_to_string("accounts/emails/welcome_subject.txt", context).strip()
    body = render_to_string("accounts/emails/welcome_body.txt", context)
    send_rendered("account.welcome", user, subject, body)
