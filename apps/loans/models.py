"""Empréstimos de equipamentos (especificação, seção 8)."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.models import NoDeleteQuerySet, TimeStampedModel
from apps.inventory.models import QUANTITY, Equipment
from apps.organization.models import Laboratory


class UsageType(models.TextChoices):
    CLASSROOM = "CLASSROOM", "Uso em sala de aula"
    EXTERNAL = "EXTERNAL", "Empréstimo externo"


class LoanStatus(models.TextChoices):
    REQUESTED = "REQUESTED", "Solicitado"
    VERIFIED = "VERIFIED", "Disponibilidade verificada"
    APPROVED = "APPROVED", "Aprovado"
    READY_FOR_PICKUP = "READY", "Pronto para retirada"
    CHECKED_OUT = "CHECKED_OUT", "Emprestado"
    RETURNED = "RETURNED", "Devolvido"
    REJECTED = "REJECTED", "Reprovado"
    EXPIRED = "EXPIRED", "Expirado"
    CANCELED = "CANCELED", "Cancelado"


OPEN_STATUSES = (
    LoanStatus.REQUESTED,
    LoanStatus.VERIFIED,
    LoanStatus.APPROVED,
    LoanStatus.READY_FOR_PICKUP,
)
COMMITTED_STATUSES = (LoanStatus.VERIFIED, LoanStatus.APPROVED, LoanStatus.READY_FOR_PICKUP)
FINAL_STATUSES = (
    LoanStatus.RETURNED,
    LoanStatus.REJECTED,
    LoanStatus.EXPIRED,
    LoanStatus.CANCELED,
)


class LoanRequest(TimeStampedModel):
    """Requisição do usuário ("carrinho"); pode ter itens de vários laboratórios."""

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="requerente",
        on_delete=models.PROTECT,
        related_name="loan_requests",
    )
    usage_type = models.CharField("tipo de uso", max_length=10, choices=UsageType.choices)
    purpose = models.TextField("finalidade", help_text="Para que os equipamentos serão usados.")
    proposed_due_date = models.DateField("data de devolução informada")
    longer_period_note = models.TextField(
        "precisa de prazo maior?",
        blank=True,
        help_text="Se precisar de mais que o prazo máximo, explique aqui; o professor ajusta.",
    )

    objects = NoDeleteQuerySet.as_manager()

    class Meta:
        verbose_name = "requisição"
        verbose_name_plural = "requisições"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Requisição #{self.pk} — {self.requester.full_name}"

    def delete(self, *args, **kwargs):
        raise PermissionError("Requisições não são apagadas.")


class LabLoanQuerySet(NoDeleteQuerySet):
    def open(self):
        return self.filter(status__in=OPEN_STATUSES)

    def overdue(self, today=None):
        today = today or timezone.localdate()
        return self.filter(status=LoanStatus.CHECKED_OUT, due_date__lt=today)


class LabLoan(TimeStampedModel):
    """Parte da requisição de um laboratório, com fluxo próprio (seção 8.2)."""

    request = models.ForeignKey(
        LoanRequest, verbose_name="requisição", on_delete=models.PROTECT, related_name="lab_loans"
    )
    laboratory = models.ForeignKey(
        Laboratory, verbose_name="laboratório", on_delete=models.PROTECT, related_name="loans"
    )
    status = models.CharField(
        "situação", max_length=12, choices=LoanStatus.choices, default=LoanStatus.REQUESTED
    )
    stage_started_at = models.DateTimeField(
        "início da etapa atual",
        default=timezone.now,
        help_text="Base para lembretes, intervenção e expiração (seção 10).",
    )
    due_date = models.DateField("data de devolução")
    term_code = models.CharField(
        "código do termo", max_length=24, unique=True, null=True, blank=True
    )
    picked_up_at = models.DateTimeField("retirado em", null=True, blank=True)
    returned_at = models.DateTimeField("devolvido em", null=True, blank=True)

    objects = LabLoanQuerySet.as_manager()

    class Meta:
        verbose_name = "pedido por laboratório"
        verbose_name_plural = "pedidos por laboratório"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["laboratory", "status"], name="loans_lab_status_idx"),
            models.Index(fields=["status", "due_date"], name="loans_status_due_idx"),
        ]

    def __str__(self):
        return f"Pedido #{self.pk} — {self.laboratory}"

    def delete(self, *args, **kwargs):
        raise PermissionError("Pedidos não são apagados.")

    @property
    def requester(self):
        return self.request.requester

    @property
    def is_overdue(self):
        return self.status == LoanStatus.CHECKED_OUT and self.due_date < timezone.localdate()

    @property
    def is_open(self):
        return self.status in OPEN_STATUSES


class LoanItem(models.Model):
    lab_loan = models.ForeignKey(
        LabLoan, verbose_name="pedido", on_delete=models.PROTECT, related_name="items"
    )
    equipment = models.ForeignKey(
        Equipment, verbose_name="equipamento", on_delete=models.PROTECT, related_name="loan_items"
    )
    requested_quantity = models.DecimalField("quantidade solicitada", **QUANTITY)
    approved_quantity = models.DecimalField(
        "quantidade aprovada", **QUANTITY, null=True, blank=True
    )
    # Devolução (seção 8.3, item 8):
    damaged_quantity = models.DecimalField("danificada", **QUANTITY, default=0)
    missing_quantity = models.DecimalField("não devolvida", **QUANTITY, default=0)
    incomplete_kits = models.DecimalField("kits incompletos", **QUANTITY, default=0)
    return_note = models.TextField("observação da devolução", blank=True)

    objects = NoDeleteQuerySet.as_manager()

    class Meta:
        verbose_name = "item do pedido"
        verbose_name_plural = "itens do pedido"
        constraints = [
            models.UniqueConstraint(fields=["lab_loan", "equipment"], name="loans_item_unique"),
            models.CheckConstraint(
                condition=Q(requested_quantity__gt=0), name="loans_item_positive_quantity"
            ),
        ]

    def __str__(self):
        return f"{self.equipment.name} × {self.requested_quantity}"

    @property
    def quantity(self):
        """Quantidade vigente: a aprovada, ou a solicitada antes da aprovação."""
        return self.requested_quantity if self.approved_quantity is None else self.approved_quantity


class LoanTransition(models.Model):
    """Histórico: quem executou cada etapa, quando e com qual justificativa."""

    lab_loan = models.ForeignKey(
        LabLoan, verbose_name="pedido", on_delete=models.PROTECT, related_name="transitions"
    )
    from_status = models.CharField("de", max_length=12, choices=LoanStatus.choices, blank=True)
    to_status = models.CharField("para", max_length=12, choices=LoanStatus.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text="Vazio quando a transição é automática.",
    )
    justification = models.TextField("justificativa", blank=True)
    created_at = models.DateTimeField("em", default=timezone.now)

    objects = NoDeleteQuerySet.as_manager()

    class Meta:
        verbose_name = "transição"
        verbose_name_plural = "transições"
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"{self.get_from_status_display()} → {self.get_to_status_display()}"


def private_storage():
    """Armazenamento privado: os termos nunca ficam em URL pública (seção 8.4)."""
    from django.core.files.storage import storages

    return storages["private"]


def signed_term_path(instance, filename):
    return f"termos/{instance.lab_loan_id}/{timezone.now():%Y%m%d%H%M%S}.pdf"


class SignedTerm(models.Model):
    """Termo de responsabilidade assinado enviado pelo requerente (seção 8.4)."""

    lab_loan = models.ForeignKey(
        LabLoan, verbose_name="pedido", on_delete=models.PROTECT, related_name="signed_terms"
    )
    file = models.FileField("arquivo", upload_to=signed_term_path, storage=private_storage)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="enviado por",
        on_delete=models.PROTECT,
        related_name="+",
    )
    uploaded_at = models.DateTimeField("enviado em", default=timezone.now)

    objects = NoDeleteQuerySet.as_manager()

    class Meta:
        verbose_name = "termo assinado"
        verbose_name_plural = "termos assinados"
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"Termo do pedido #{self.lab_loan_id} ({self.uploaded_at:%d/%m/%Y %H:%M})"


# ---------------------------------------------------------------------------
# Ocorrências e bloqueios (seções 4.7 e 8.5)
# ---------------------------------------------------------------------------
class Occurrence(models.Model):
    lab_loan = models.ForeignKey(
        LabLoan, verbose_name="pedido", on_delete=models.PROTECT, related_name="occurrences"
    )
    description = models.TextField("descrição")
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="registrada por",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("em", default=timezone.now)

    objects = NoDeleteQuerySet.as_manager()

    class Meta:
        verbose_name = "ocorrência"
        verbose_name_plural = "ocorrências"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Ocorrência no pedido #{self.lab_loan_id}"


class BlockOrigin(models.TextChoices):
    OVERDUE = "OVERDUE", "Atraso na devolução"
    OCCURRENCE = "OCCURRENCE", "Ocorrência na devolução"


class UserBlockQuerySet(NoDeleteQuerySet):
    def active(self):
        return self.filter(released_at__isnull=True)


class UserBlock(models.Model):
    """Impede novas requisições em todo o sistema enquanto estiver ativo."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuário",
        on_delete=models.PROTECT,
        related_name="blocks",
    )
    origin = models.CharField("origem", max_length=10, choices=BlockOrigin.choices)
    laboratory = models.ForeignKey(
        Laboratory, verbose_name="laboratório", on_delete=models.PROTECT, related_name="+"
    )
    lab_loan = models.ForeignKey(
        LabLoan, verbose_name="pedido", on_delete=models.PROTECT, related_name="blocks"
    )
    occurrence = models.ForeignKey(
        Occurrence,
        verbose_name="ocorrência",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="blocks",
    )
    created_at = models.DateTimeField("bloqueado em", default=timezone.now)
    released_at = models.DateTimeField("liberado em", null=True, blank=True)
    released_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="liberado por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    release_memo = models.TextField("memorando de liberação", blank=True)

    objects = UserBlockQuerySet.as_manager()

    class Meta:
        verbose_name = "bloqueio"
        verbose_name_plural = "bloqueios"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["lab_loan", "origin"],
                condition=Q(released_at__isnull=True),
                name="loans_one_active_block_per_loan_origin",
            ),
        ]

    def __str__(self):
        return f"{self.user.full_name} — {self.get_origin_display()}"

    @property
    def is_active(self):
        return self.released_at is None
