"""Inventário por quantidade (especificação, seção 7).

As quantidades de um equipamento nunca são digitadas: são derivadas do livro
de movimentações (StockMovement), que é imutável.
"""

from decimal import Decimal

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Case, DecimalField, F, Q, Sum, Value, When
from django.utils import timezone

from apps.core.models import NoDeleteQuerySet, SoftDeleteModel, TimeStampedModel
from apps.core.text import normalize_search
from apps.organization.models import Laboratory

QUANTITY = {"max_digits": 12, "decimal_places": 3}


# ---------------------------------------------------------------------------
# Unidades e categorias
# ---------------------------------------------------------------------------
class Dimension(models.TextChoices):
    COUNT = "COUNT", "Contagem"
    VOLUME = "VOLUME", "Volume"
    MASS = "MASS", "Massa"
    LENGTH = "LENGTH", "Comprimento"


class UnitOfMeasure(TimeStampedModel, SoftDeleteModel):
    """Unidade em que as quantidades de um equipamento são registradas (seção 7.3)."""

    name = models.CharField("nome", max_length=50, unique=True)
    symbol = models.CharField("símbolo", max_length=10, unique=True)
    dimension = models.CharField("grandeza", max_length=10, choices=Dimension.choices)
    decimal_places = models.PositiveSmallIntegerField(
        "casas decimais",
        default=0,
        help_text="0 para unidades inteiras (ex.: unidade, par). Máximo 3.",
    )

    class Meta:
        verbose_name = "unidade de medida"
        verbose_name_plural = "unidades de medida"
        ordering = ["dimension", "name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(decimal_places__lte=3), name="inventory_unit_max_3_decimals"
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.symbol})"

    @property
    def allows_decimal(self):
        return self.decimal_places > 0


class Behavior(models.TextChoices):
    DURABLE = "DURABLE", "Durável"
    KIT = "KIT", "Kit"
    CONSUMABLE = "CONSUMABLE", "Consumível"


class EquipmentCategory(TimeStampedModel, SoftDeleteModel):
    """Categoria de equipamento; o comportamento define as regras (seção 7.1)."""

    name = models.CharField("nome", max_length=80, unique=True)
    behavior = models.CharField("comportamento", max_length=12, choices=Behavior.choices)

    class Meta:
        verbose_name = "categoria"
        verbose_name_plural = "categorias"
        ordering = ["name"]

    def __str__(self):
        return self.name


# ---------------------------------------------------------------------------
# Equipamento
# ---------------------------------------------------------------------------
class Equipment(TimeStampedModel, SoftDeleteModel):
    laboratory = models.ForeignKey(
        Laboratory, verbose_name="laboratório", on_delete=models.PROTECT, related_name="equipment"
    )
    code = models.CharField("código", max_length=40, unique=True)
    name = models.CharField("nome", max_length=200)
    category = models.ForeignKey(
        EquipmentCategory, verbose_name="categoria", on_delete=models.PROTECT, related_name="+"
    )
    unit = models.ForeignKey(
        UnitOfMeasure, verbose_name="unidade de medida", on_delete=models.PROTECT, related_name="+"
    )
    description = models.TextField("descrição", blank=True)
    kit_contents = models.TextField(
        "conteúdo do kit", blank=True, help_text="Somente para kits: o que compõe cada kit."
    )
    patrimony = models.TextField(
        "patrimônio(s)", blank=True, help_text="Números de tombamento, se houver (texto livre)."
    )
    location = models.CharField(
        "localização",
        max_length=200,
        blank=True,
        help_text="Onde fica guardado. Visível só para a equipe do laboratório.",
    )
    photo = models.ImageField("foto", upload_to="equipamentos/%Y/", blank=True)
    min_stock = models.DecimalField(
        "estoque mínimo",
        **QUANTITY,
        null=True,
        blank=True,
        help_text="Consumíveis: alerta quando o disponível ficar igual ou abaixo deste valor.",
    )
    last_verified_at = models.DateTimeField("última verificação", null=True, blank=True)
    search_text = models.TextField("texto de busca", blank=True, default="", editable=False)

    class Meta:
        verbose_name = "equipamento"
        verbose_name_plural = "equipamentos"
        ordering = ["name"]
        indexes = [
            models.Index(fields=["laboratory", "is_active"], name="inventory_eq_lab_idx"),
            # Busca por trechos do nome ou código, sem acentos (extensão pg_trgm).
            GinIndex(
                fields=["search_text"], name="inventory_eq_search_trgm", opclasses=["gin_trgm_ops"]
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.code})"

    def save(self, *args, **kwargs):
        self.search_text = normalize_search(f"{self.code} {self.name}")
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and {"code", "name"} & set(update_fields):
            kwargs["update_fields"] = {*update_fields, "search_text"}
        super().save(*args, **kwargs)

    @property
    def behavior(self):
        return self.category.behavior

    @property
    def is_consumable(self):
        return self.behavior == Behavior.CONSUMABLE

    @property
    def is_kit(self):
        return self.behavior == Behavior.KIT

    def clean(self):
        super().clean()
        errors = {}
        if self.category_id and self.unit_id:
            if self.category.behavior != Behavior.CONSUMABLE and self.unit.allows_decimal:
                errors["unit"] = "Duráveis e kits usam unidades inteiras (ex.: unidade, par)."
        if self.pk and self.unit_id:
            original = (
                Equipment.objects.filter(pk=self.pk).values_list("unit_id", flat=True).first()
            )
            if original != self.unit_id and self.movements.exists():
                errors["unit"] = (
                    "A unidade não pode ser alterada depois que há movimentações. "
                    "Cadastre um novo equipamento e transfira o saldo por ajuste."
                )
        if self.min_stock is not None and self.min_stock < 0:
            errors["min_stock"] = "O estoque mínimo não pode ser negativo."
        if errors:
            raise ValidationError(errors)

    # Saldos -------------------------------------------------------------------
    def balances(self):
        return compute_balances(self)

    def quantity_is_valid(self, value: Decimal) -> bool:
        """A quantidade respeita as casas decimais da unidade?"""
        exponent = value.normalize().as_tuple().exponent
        decimals = -exponent if exponent < 0 else 0
        return value > 0 and decimals <= self.unit.decimal_places


# ---------------------------------------------------------------------------
# Livro de movimentações
# ---------------------------------------------------------------------------
class MovementKind(models.TextChoices):
    ENTRY = "ENTRY", "Entrada"
    ADJUSTMENT_INCREASE = "ADJ_INC", "Ajuste (acréscimo)"
    ADJUSTMENT_DECREASE = "ADJ_DEC", "Ajuste (redução)"
    COMMIT = "COMMIT", "Comprometimento"
    RELEASE = "RELEASE", "Liberação"
    CHECKOUT = "CHECKOUT", "Retirada"
    RETURN = "RETURN", "Devolução"
    DAMAGE = "DAMAGE", "Dano"
    REPAIR = "REPAIR", "Conserto"
    WRITE_OFF = "WRITE_OFF", "Baixa definitiva"
    CONSUMPTION = "CONSUMPTION", "Consumo"
    TRANSFER_OUT = "TRANSFER_OUT", "Transferência (saída)"
    TRANSFER_IN = "TRANSFER_IN", "Transferência (entrada)"
    KIT_INCOMPLETE = "KIT_INCOMPLETE", "Kit incompleto"
    KIT_RESTORED = "KIT_RESTORED", "Kit recomposto"


# Efeito de cada tipo sobre os saldos: (total, danificada, emprestada, comprometida, incompletos).
# A quantidade da movimentação é sempre positiva; o sinal vem daqui.
EFFECTS = {
    MovementKind.ENTRY: (1, 0, 0, 0, 0),
    MovementKind.ADJUSTMENT_INCREASE: (1, 0, 0, 0, 0),
    MovementKind.ADJUSTMENT_DECREASE: (-1, 0, 0, 0, 0),
    MovementKind.COMMIT: (0, 0, 0, 1, 0),
    MovementKind.RELEASE: (0, 0, 0, -1, 0),
    MovementKind.CHECKOUT: (0, 0, 1, -1, 0),
    MovementKind.RETURN: (0, 0, -1, 0, 0),
    MovementKind.DAMAGE: (0, 1, 0, 0, 0),
    MovementKind.REPAIR: (0, -1, 0, 0, 0),
    MovementKind.WRITE_OFF: (-1, -1, 0, 0, 0),
    MovementKind.CONSUMPTION: (-1, 0, 0, -1, 0),
    MovementKind.TRANSFER_OUT: (-1, 0, 0, 0, 0),
    MovementKind.TRANSFER_IN: (1, 0, 0, 0, 0),
    MovementKind.KIT_INCOMPLETE: (0, 0, 0, 0, 1),
    MovementKind.KIT_RESTORED: (0, 0, 0, 0, -1),
}
BUCKETS = ("total", "damaged", "loaned", "committed", "incomplete")


class StockMovement(models.Model):
    """Registro imutável de toda alteração de quantidade (seção 7.4)."""

    equipment = models.ForeignKey(
        Equipment, verbose_name="equipamento", on_delete=models.PROTECT, related_name="movements"
    )
    kind = models.CharField("tipo", max_length=16, choices=MovementKind.choices)
    quantity = models.DecimalField("quantidade", **QUANTITY)
    note = models.TextField("observação", blank=True)
    reference = models.CharField(
        "referência", max_length=100, blank=True, help_text="Ex.: pedido, transferência."
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="registrado por",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField("em", default=timezone.now, db_index=True)

    objects = NoDeleteQuerySet.as_manager()

    class Meta:
        verbose_name = "movimentação"
        verbose_name_plural = "movimentações"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["equipment", "-created_at"], name="inventory_mov_eq_date_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="inventory_movement_positive_quantity"
            ),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} de {self.quantity} — {self.equipment}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("Movimentações não podem ser alteradas.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Movimentações não podem ser apagadas.")


def _bucket_expression(index):
    whens = [
        When(kind=kind, then=F("quantity") * Value(effect[index]))
        for kind, effect in EFFECTS.items()
        if effect[index]
    ]
    return Sum(
        Case(*whens, default=Value(0), output_field=DecimalField(**QUANTITY)),
        default=Decimal("0"),
    )


def compute_balances(equipment) -> dict:
    """Saldos do equipamento a partir do livro de movimentações."""
    values = StockMovement.objects.filter(equipment=equipment).aggregate(
        **{bucket: _bucket_expression(i) for i, bucket in enumerate(BUCKETS)}
    )
    values = {key: value or Decimal("0") for key, value in values.items()}
    values["available"] = (
        values["total"] - values["damaged"] - values["loaned"] - values["committed"]
    )
    return values


# ---------------------------------------------------------------------------
# Alterações pendentes (seção 7.5) e transferências (seção 7.7)
# ---------------------------------------------------------------------------
class RequestStatus(models.TextChoices):
    PENDING = "PENDING", "Pendente"
    APPROVED = "APPROVED", "Aprovada"
    REJECTED = "REJECTED", "Recusada"
    EXPIRED = "EXPIRED", "Expirada"


class ChangeKind(models.TextChoices):
    CREATE = "CREATE", "Cadastro de equipamento"
    UPDATE = "UPDATE", "Edição de dados"
    STOCK = "STOCK", "Movimentação de estoque"


class EquipmentChangeRequest(TimeStampedModel):
    """Alteração proposta por bolsista de laboratório, sem efeito até a aprovação."""

    laboratory = models.ForeignKey(
        Laboratory, verbose_name="laboratório", on_delete=models.PROTECT, related_name="+"
    )
    equipment = models.ForeignKey(
        Equipment,
        verbose_name="equipamento",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="change_requests",
    )
    kind = models.CharField("tipo", max_length=10, choices=ChangeKind.choices)
    payload = models.JSONField("dados propostos", default=dict)
    photo = models.ImageField("foto proposta", upload_to="equipamentos/pendentes/", blank=True)
    justification = models.TextField("justificativa", blank=True)
    status = models.CharField(
        "situação", max_length=10, choices=RequestStatus.choices, default=RequestStatus.PENDING
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="solicitado por",
        on_delete=models.PROTECT,
        related_name="+",
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="decidido por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    decided_at = models.DateTimeField("decidido em", null=True, blank=True)
    decision_reason = models.TextField("motivo da decisão", blank=True)

    objects = NoDeleteQuerySet.as_manager()

    class Meta:
        verbose_name = "alteração pendente"
        verbose_name_plural = "alterações pendentes"
        ordering = ["-created_at"]

    def __str__(self):
        target = self.equipment or self.payload.get("name", "novo equipamento")
        return f"{self.get_kind_display()} — {target}"

    def delete(self, *args, **kwargs):
        raise PermissionError("Pedidos de alteração não são apagados.")


class TransferRequest(TimeStampedModel):
    """Transferência permanente de quantidade entre laboratórios do mesmo centro.

    Requisitada pelo professor do laboratório de destino e decidida pelo
    professor do laboratório de origem (seção 7.7).
    """

    source_equipment = models.ForeignKey(
        Equipment,
        verbose_name="equipamento de origem",
        on_delete=models.PROTECT,
        related_name="transfers_out",
    )
    destination_laboratory = models.ForeignKey(
        Laboratory,
        verbose_name="laboratório de destino",
        on_delete=models.PROTECT,
        related_name="+",
    )
    target_equipment = models.ForeignKey(
        Equipment,
        verbose_name="equipamento de destino",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="transfers_in",
        help_text="Cadastro existente no destino; vazio = cria um novo na aprovação.",
    )
    quantity = models.DecimalField("quantidade solicitada", **QUANTITY)
    approved_quantity = models.DecimalField(
        "quantidade aprovada", **QUANTITY, null=True, blank=True
    )
    justification = models.TextField("justificativa")
    status = models.CharField(
        "situação", max_length=10, choices=RequestStatus.choices, default=RequestStatus.PENDING
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="solicitado por",
        on_delete=models.PROTECT,
        related_name="+",
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="decidido por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    decided_at = models.DateTimeField("decidido em", null=True, blank=True)
    decision_reason = models.TextField("motivo da decisão", blank=True)

    objects = NoDeleteQuerySet.as_manager()

    class Meta:
        verbose_name = "transferência"
        verbose_name_plural = "transferências"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="inventory_transfer_positive_quantity"
            ),
        ]

    def __str__(self):
        return (
            f"{self.quantity} × {self.source_equipment.name}: "
            f"{self.source_equipment.laboratory} → {self.destination_laboratory}"
        )

    @property
    def source_laboratory(self):
        return self.source_equipment.laboratory

    def delete(self, *args, **kwargs):
        raise PermissionError("Transferências não são apagadas.")


def balances_for(equipment_ids) -> dict:
    """Saldos de vários equipamentos numa única consulta (usado nas listagens)."""
    rows = (
        StockMovement.objects.filter(equipment_id__in=list(equipment_ids))
        .values("equipment_id")
        .annotate(**{bucket: _bucket_expression(i) for i, bucket in enumerate(BUCKETS)})
    )
    result = {}
    for row in rows:
        values = {bucket: row[bucket] or Decimal("0") for bucket in BUCKETS}
        values["available"] = (
            values["total"] - values["damaged"] - values["loaned"] - values["committed"]
        )
        result[row["equipment_id"]] = values
    return result


EMPTY_BALANCES = {bucket: Decimal("0") for bucket in (*BUCKETS, "available")}
