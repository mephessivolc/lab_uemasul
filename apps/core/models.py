"""Modelos abstratos compartilhados pelos demais apps."""

from django.db import models


class TimeStampedModel(models.Model):
    """Registra quando o objeto foi criado e alterado pela última vez."""

    created_at = models.DateTimeField("criado em", auto_now_add=True)
    updated_at = models.DateTimeField("atualizado em", auto_now=True)

    class Meta:
        abstract = True


class NoDeleteQuerySet(models.QuerySet):
    """Impede exclusão em massa (queryset.delete()), que ignoraria Model.delete()."""

    def delete(self):
        raise PermissionError("Exclusão física não é permitida. Inative os registros.")


class ActiveQuerySet(NoDeleteQuerySet):
    def active(self):
        return self.filter(is_active=True)

    def inactive(self):
        return self.filter(is_active=False)


class SoftDeleteModel(models.Model):
    """Registro que nunca é apagado do banco: "remover" significa inativar.

    Especificação, seção 0: nenhum registro é excluído fisicamente.
    """

    is_active = models.BooleanField("ativo", default=True)

    objects = ActiveQuerySet.as_manager()

    class Meta:
        abstract = True

    def delete(self, *args, **kwargs):
        raise PermissionError(
            "Exclusão física não é permitida. Use deactivate() para inativar o registro."
        )

    def deactivate(self):
        self.is_active = False
        self.save(update_fields=["is_active"])

    def reactivate(self):
        self.is_active = True
        self.save(update_fields=["is_active"])


class ReasonKind(models.TextChoices):
    LOAN_REJECTION = "LOAN_REJECTION", "Reprovação de pedido"
    LOAN_ADJUSTMENT = "LOAN_ADJUSTMENT", "Ajuste na aprovação de pedido"
    CHANGE_REJECTION = "CHANGE_REJECTION", "Recusa de alteração de equipamento"
    TRANSFER_DECISION = "TRANSFER_DECISION", "Decisão sobre transferência"


class ReasonTemplate(TimeStampedModel, SoftDeleteModel):
    """Motivo padrão (seção 9): sugerido no formulário e editável na hora.

    O texto final enviado fica gravado no registro; mudar o catálogo não
    altera o histórico.
    """

    kind = models.CharField("uso", max_length=20, choices=ReasonKind.choices)
    text = models.TextField("texto")
    laboratory = models.ForeignKey(
        "organization.Laboratory",
        verbose_name="laboratório",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        help_text="Vazio = vale para todos os laboratórios.",
    )

    class Meta:
        verbose_name = "motivo padrão"
        verbose_name_plural = "motivos padrão"
        ordering = ["kind", "text"]

    def __str__(self):
        return self.text[:80]
