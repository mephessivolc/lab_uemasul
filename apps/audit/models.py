"""Registro imutável de alterações (especificação, seção 12)."""

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone

from apps.core.models import NoDeleteQuerySet


class AuditAction(models.TextChoices):
    CREATE = "CREATE", "Criação"
    UPDATE = "UPDATE", "Alteração"


class AuditLog(models.Model):
    created_at = models.DateTimeField("em", default=timezone.now, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text="Vazio = rotina automática do sistema.",
    )
    action = models.CharField("ação", max_length=6, choices=AuditAction.choices)
    content_type = models.ForeignKey(
        ContentType, verbose_name="tipo de registro", on_delete=models.PROTECT
    )
    object_id = models.CharField("identificador", max_length=64)
    object_repr = models.CharField("registro", max_length=255)
    changes = models.JSONField("alterações", default=dict)
    # Escopo, para cada papel ver a auditoria da sua área (seção 12).
    laboratory = models.ForeignKey(
        "organization.Laboratory",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    course = models.ForeignKey(
        "organization.Course", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    center = models.ForeignKey(
        "organization.Center", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    objects = NoDeleteQuerySet.as_manager()

    class Meta:
        verbose_name = "registro de auditoria"
        verbose_name_plural = "auditoria"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["content_type", "object_id"], name="audit_object_idx"),
        ]

    def __str__(self):
        return f"{self.get_action_display()} — {self.object_repr}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("Registros de auditoria não podem ser alterados.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Registros de auditoria não podem ser apagados.")
