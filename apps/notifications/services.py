"""Envio de e-mails com registro (seção 11.2).

Um e-mail por destinatário (ninguém vê o endereço dos outros). Com
EMAIL_DELIVERY = "queue" (padrão), a mensagem é registrada e enviada em
segundo plano pela rotina automática, e a tela do usuário responde na hora,
mesmo que o servidor de e-mail esteja lento. Falhas são reenviadas.
"""

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils import timezone

from .models import MessageStatus, OutboundMessage

logger = logging.getLogger(__name__)


def absolute_url(path: str) -> str:
    return f"{settings.SITE_URL}{path}"


def _deliver(message: OutboundMessage) -> None:
    message.attempts += 1
    try:
        send_mail(
            settings.EMAIL_SUBJECT_PREFIX + message.subject,
            message.body,
            None,
            [message.recipient_email],
        )
    except Exception as error:  # noqa: BLE001 - qualquer falha de envio é registrada
        logger.warning("Falha ao enviar e-mail %s: %s", message.pk, error)
        message.status = MessageStatus.FAILED
        message.last_error = str(error)[:2000]
    else:
        message.status = MessageStatus.SENT
        message.sent_at = timezone.now()
        message.last_error = ""
    message.save()


def notify(event: str, recipients, subject: str, template: str, context: dict) -> list:
    """Renderiza e envia a mensagem para cada destinatário (usuários)."""
    sent, seen = [], set()
    for user in recipients:
        if user is None or not user.is_active or not user.email:
            continue
        email = user.email.lower()
        if email in seen:
            continue
        seen.add(email)
        body = render_to_string(
            f"notifications/{template}.txt",
            {
                **context,
                "recipient": user,
                "site_name": settings.SITE_NAME,
                "site_url": settings.SITE_URL,
            },
        )
        message = OutboundMessage.objects.create(
            event=event, recipient=user, recipient_email=email, subject=subject, body=body
        )
        _dispatch(message)
        sent.append(message)
    return sent


def _dispatch(message: OutboundMessage) -> None:
    if settings.EMAIL_DELIVERY == "immediate":
        _deliver(message)


def deliver_pending() -> int:
    """Envia os e-mails pendentes e reenvia os que falharam (rotina automática)."""
    pending = OutboundMessage.objects.filter(
        status__in=(MessageStatus.FAILED, MessageStatus.PENDING),
        attempts__lt=settings.EMAIL_MAX_ATTEMPTS,
    )
    count = 0
    for message in pending.order_by("created_at")[:500]:
        _deliver(message)
        count += message.status == MessageStatus.SENT
    return count


retry_failed = deliver_pending  # nome anterior, mantido por compatibilidade


def send_rendered(event: str, user, subject: str, body: str):
    """Envia um e-mail já redigido (ex.: boas-vindas do cadastro), com registro."""
    if not (user and user.is_active and user.email):
        return None
    message = OutboundMessage.objects.create(
        event=event, recipient=user, recipient_email=user.email.lower(), subject=subject, body=body
    )
    _dispatch(message)
    return message
