"""Registro dos e-mails enviados (seção 11.2) e dos lembretes já disparados."""

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import NoDeleteQuerySet


class MessageStatus(models.TextChoices):
    PENDING = "PENDING", "Pendente"
    SENT = "SENT", "Enviado"
    FAILED = "FAILED", "Falhou"


class OutboundMessage(models.Model):
    created_at = models.DateTimeField("criado em", default=timezone.now, db_index=True)
    event = models.CharField("evento", max_length=60)
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="destinatário",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    recipient_email = models.EmailField("e-mail")
    subject = models.CharField("assunto", max_length=255)
    body = models.TextField("mensagem")
    status = models.CharField(
        "situação", max_length=8, choices=MessageStatus.choices, default=MessageStatus.PENDING
    )
    attempts = models.PositiveSmallIntegerField("tentativas", default=0)
    last_error = models.TextField("último erro", blank=True)
    sent_at = models.DateTimeField("enviado em", null=True, blank=True)

    objects = NoDeleteQuerySet.as_manager()

    class Meta:
        verbose_name = "e-mail"
        verbose_name_plural = "e-mails enviados"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "attempts"], name="notif_msg_status_idx")]

    def __str__(self):
        return f"{self.subject} → {self.recipient_email}"


class ReminderLog(models.Model):
    """Garante que cada lembrete automático seja enviado uma única vez."""

    key = models.CharField(max_length=200, unique=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "lembrete enviado"
        verbose_name_plural = "lembretes enviados"

    def __str__(self):
        return self.key
