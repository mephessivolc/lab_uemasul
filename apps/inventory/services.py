"""Regras de negócio do inventário (seção 7).

Toda alteração de quantidade passa por record_movement(), que trava o
equipamento, grava a movimentação e garante que nenhum saldo fique negativo.
Alterações de bolsista viram pedidos pendentes (seção 7.5).
"""

from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core import events

from . import policies
from .models import (
    BUCKETS,
    EFFECTS,
    ChangeKind,
    Equipment,
    EquipmentCategory,
    EquipmentChangeRequest,
    MovementKind,
    RequestStatus,
    StockMovement,
    TransferRequest,
    UnitOfMeasure,
    compute_balances,
)

# Campos editáveis de um equipamento (o laboratório só muda por transferência).
EDITABLE_FIELDS = (
    "code",
    "name",
    "category",
    "unit",
    "description",
    "kit_contents",
    "patrimony",
    "location",
    "min_stock",
)

# Movimentações que a equipe registra manualmente (as demais vêm dos
# empréstimos e das transferências).
MANUAL_KINDS = {
    MovementKind.ENTRY: "Entrada (aquisição)",
    MovementKind.ADJUSTMENT_INCREASE: "Ajuste — acréscimo",
    MovementKind.ADJUSTMENT_DECREASE: "Ajuste — redução",
    MovementKind.REPAIR: "Conserto (danificado → disponível)",
    MovementKind.KIT_RESTORED: "Kit recomposto",
}
NOTE_REQUIRED = {
    MovementKind.ADJUSTMENT_INCREASE,
    MovementKind.ADJUSTMENT_DECREASE,
    MovementKind.WRITE_OFF,
}


# ---------------------------------------------------------------------------
# Movimentações
# ---------------------------------------------------------------------------
def parse_quantity(value) -> Decimal:
    try:
        quantity = Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError) as error:
        raise ValidationError("Quantidade inválida.") from error
    return quantity


def validate_quantity(equipment, quantity: Decimal) -> Decimal:
    if quantity <= 0:
        raise ValidationError("A quantidade deve ser maior que zero.")
    if not equipment.quantity_is_valid(quantity):
        places = equipment.unit.decimal_places
        detail = "números inteiros" if places == 0 else f"até {places} casa(s) decimal(is)"
        raise ValidationError(f"A unidade {equipment.unit.symbol} aceita {detail}.")
    return quantity


@transaction.atomic
def record_movement(actor, equipment, kind, quantity, *, note="", reference=""):
    """Grava uma movimentação garantindo saldos coerentes (uso interno dos serviços)."""
    equipment = Equipment.objects.select_for_update().get(pk=equipment.pk)
    quantity = validate_quantity(equipment, parse_quantity(quantity))
    if kind in (MovementKind.KIT_INCOMPLETE, MovementKind.KIT_RESTORED) and not equipment.is_kit:
        raise ValidationError("Esta movimentação só se aplica a kits.")
    if kind in NOTE_REQUIRED and not note.strip():
        raise ValidationError("Informe o motivo desta movimentação.")

    before = compute_balances(equipment)
    after = dict(before)
    for index, bucket in enumerate(BUCKETS):
        after[bucket] += EFFECTS[kind][index] * quantity
    after["available"] = after["total"] - after["damaged"] - after["loaned"] - after["committed"]

    labels = {
        "total": "o total",
        "damaged": "a quantidade danificada",
        "loaned": "a quantidade emprestada",
        "committed": "a quantidade comprometida",
        "incomplete": "a quantidade de kits incompletos",
        "available": "o disponível",
    }
    for bucket, label in labels.items():
        if after[bucket] < 0:
            raise ValidationError(f"Quantidade maior que o saldo: {label} ficaria negativo.")
    if equipment.is_kit and after["incomplete"] > after["total"]:
        raise ValidationError("Há mais kits incompletos do que kits cadastrados.")

    movement = StockMovement.objects.create(
        equipment=equipment,
        kind=kind,
        quantity=quantity,
        note=note.strip(),
        reference=reference,
        created_by=actor,
    )
    minimum = equipment.min_stock
    if (
        minimum is not None
        and equipment.is_consumable
        and before["available"] > minimum >= after["available"]
    ):
        # Avisa só ao cruzar o limite, para não repetir a cada movimentação.
        events.publish("inventory.low_stock", equipment=equipment, available=after["available"])
    return movement


# ---------------------------------------------------------------------------
# Cadastro e edição
# ---------------------------------------------------------------------------
def _serialize(data: dict) -> dict:
    """Converte os dados do formulário em JSON (para alterações pendentes)."""
    result = {}
    for key, value in data.items():
        if isinstance(value, EquipmentCategory | UnitOfMeasure):
            result[key] = value.pk
        elif isinstance(value, Decimal):
            result[key] = str(value)
        else:
            result[key] = value
    return result


def _deserialize(data: dict) -> dict:
    result = dict(data)
    if result.get("category") is not None:
        result["category"] = EquipmentCategory.objects.get(pk=result["category"])
    if result.get("unit") is not None:
        result["unit"] = UnitOfMeasure.objects.get(pk=result["unit"])
    if result.get("min_stock") not in (None, ""):
        result["min_stock"] = Decimal(str(result["min_stock"]))
    else:
        result["min_stock"] = None
    return result


def _check_code(code, ignore=None):
    queryset = Equipment.objects.filter(code__iexact=code.strip())
    if ignore is not None:
        queryset = queryset.exclude(pk=ignore.pk)
    if queryset.exists():
        raise ValidationError({"code": "Já existe um equipamento com este código."})


def _apply_create(actor, laboratory, data, initial_quantity, photo=None):
    data = _deserialize(data)
    _check_code(data["code"])
    equipment = Equipment(laboratory=laboratory, **{k: data.get(k) for k in EDITABLE_FIELDS})
    for text_field in ("description", "kit_contents", "patrimony", "location"):
        setattr(equipment, text_field, getattr(equipment, text_field) or "")
    if photo:
        equipment.photo = photo
    equipment.full_clean()
    equipment.save()
    if initial_quantity:
        record_movement(
            actor, equipment, MovementKind.ENTRY, initial_quantity, note="Cadastro inicial."
        )
    return equipment


def _apply_update(equipment, data, photo=None):
    data = _deserialize(data)
    _check_code(data["code"], ignore=equipment)
    for field in EDITABLE_FIELDS:
        value = data.get(field)
        if field in ("description", "kit_contents", "patrimony", "location"):
            value = value or ""
        setattr(equipment, field, value)
    if photo:
        equipment.photo = photo
    equipment.full_clean()
    equipment.save()
    return equipment


def _pending(actor, laboratory, kind, payload, *, equipment=None, photo=None, justification=""):
    change = EquipmentChangeRequest.objects.create(
        laboratory=laboratory,
        equipment=equipment,
        kind=kind,
        payload=payload,
        photo=photo or "",
        justification=justification.strip(),
        requested_by=actor,
    )
    events.publish("inventory.change_requested", change=change, actor=actor)
    return change


@transaction.atomic
def create_equipment(
    actor, laboratory, data, *, initial_quantity=None, photo=None, justification=""
):
    """Cadastra um equipamento. Retorna (objeto, pendente?).

    Professor (ou substituto) e ADM: efeito imediato. Bolsista de laboratório:
    gera alteração pendente de aprovação.
    """
    if not laboratory.is_active:
        raise ValidationError("O laboratório está inativo.")
    payload = _serialize(data)
    if initial_quantity is not None:
        payload["initial_quantity"] = str(initial_quantity)
    if policies.applies_directly(actor, laboratory):
        return _apply_create(actor, laboratory, payload, initial_quantity, photo), False
    if policies.can_manage_equipment(actor, laboratory):
        _check_code(payload["code"])
        return (
            _pending(
                actor,
                laboratory,
                ChangeKind.CREATE,
                payload,
                photo=photo,
                justification=justification,
            ),
            True,
        )
    raise PermissionDenied("Você não pode cadastrar equipamentos neste laboratório.")


@transaction.atomic
def update_equipment(actor, equipment, data, *, photo=None, justification=""):
    """Edita os dados de um equipamento. Retorna (objeto, pendente?)."""
    laboratory = equipment.laboratory
    payload = _serialize(data)
    if policies.applies_directly(actor, laboratory):
        return _apply_update(equipment, payload, photo), False
    if policies.can_manage_equipment(actor, laboratory):
        _check_code(payload["code"], ignore=equipment)
        return (
            _pending(
                actor,
                laboratory,
                ChangeKind.UPDATE,
                payload,
                equipment=equipment,
                photo=photo,
                justification=justification,
            ),
            True,
        )
    raise PermissionDenied("Você não pode editar equipamentos deste laboratório.")


@transaction.atomic
def change_stock(actor, equipment, kind, quantity, *, note=""):
    """Entrada, ajuste, conserto ou kit recomposto. Retorna (objeto, pendente?)."""
    if kind not in MANUAL_KINDS:
        raise ValidationError("Tipo de movimentação não permitido aqui.")
    laboratory = equipment.laboratory
    quantity = validate_quantity(equipment, parse_quantity(quantity))
    if kind in NOTE_REQUIRED and not note.strip():
        raise ValidationError("Informe o motivo desta movimentação.")
    if policies.applies_directly(actor, laboratory):
        return record_movement(actor, equipment, kind, quantity, note=note), False
    if policies.can_manage_equipment(actor, laboratory):
        payload = {"movement": kind, "quantity": str(quantity), "note": note.strip()}
        return (
            _pending(actor, laboratory, ChangeKind.STOCK, payload, equipment=equipment),
            True,
        )
    raise PermissionDenied("Você não pode movimentar equipamentos deste laboratório.")


@transaction.atomic
def write_off(actor, equipment, quantity, *, note):
    """Baixa definitiva de unidades danificadas (professor ou substituto, e ADM)."""
    if not policies.can_deactivate(actor, equipment.laboratory):
        raise PermissionDenied("Somente o professor responsável dá baixa definitiva.")
    return record_movement(actor, equipment, MovementKind.WRITE_OFF, quantity, note=note)


@transaction.atomic
def deactivate_equipment(actor, equipment):
    if not policies.can_deactivate(actor, equipment.laboratory):
        raise PermissionDenied("Somente o professor responsável inativa equipamentos.")
    balances = compute_balances(equipment)
    if balances["loaned"] > 0 or balances["committed"] > 0:
        raise ValidationError(
            "Há quantidades emprestadas ou comprometidas em pedidos. Conclua-os antes de inativar."
        )
    equipment.deactivate()
    return equipment


# ---------------------------------------------------------------------------
# Decisão sobre alterações pendentes
# ---------------------------------------------------------------------------
@transaction.atomic
def decide_change(actor, change, *, approve: bool, reason=""):
    change = EquipmentChangeRequest.objects.select_for_update().get(pk=change.pk)
    if change.status != RequestStatus.PENDING:
        raise ValidationError("Este pedido já foi decidido.")
    if not policies.can_decide_change(actor, change):
        raise PermissionDenied("Você não pode decidir alterações deste laboratório.")
    if not approve and not reason.strip():
        raise ValidationError("Informe o motivo da recusa.")

    if approve:
        payload = change.payload
        photo = change.photo if change.photo else None
        if change.kind == ChangeKind.CREATE:
            quantity = payload.get("initial_quantity")
            change.equipment = _apply_create(
                change.requested_by,
                change.laboratory,
                payload,
                Decimal(quantity) if quantity else None,
                photo,
            )
        elif change.kind == ChangeKind.UPDATE:
            _apply_update(change.equipment, payload, photo)
        else:
            record_movement(
                change.requested_by,
                change.equipment,
                payload["movement"],
                payload["quantity"],
                note=payload.get("note", ""),
                reference=f"Alteração #{change.pk}",
            )

    change.status = RequestStatus.APPROVED if approve else RequestStatus.REJECTED
    change.decided_by = actor
    change.decided_at = timezone.now()
    change.decision_reason = reason.strip()
    change.save()
    events.publish("inventory.change_decided", change=change, actor=actor)
    return change


# ---------------------------------------------------------------------------
# Transferências (seção 7.7)
# ---------------------------------------------------------------------------
@transaction.atomic
def request_transfer(actor, source, destination, quantity, *, justification, target=None):
    if not policies.can_request_transfer(actor, destination):
        raise PermissionDenied("Somente o professor do laboratório de destino pode requisitar.")
    if source.laboratory_id == destination.pk:
        raise ValidationError("O equipamento já pertence a este laboratório.")
    if source.laboratory.course.center_id != destination.course.center_id:
        raise ValidationError("Transferências só são permitidas dentro do mesmo centro.")
    if not (source.is_active and destination.is_active):
        raise ValidationError("Equipamento ou laboratório inativo.")
    if not justification.strip():
        raise ValidationError("Informe a justificativa.")
    if target is not None:
        if target.laboratory_id != destination.pk or not target.is_active:
            raise ValidationError("O equipamento de destino deve ser do seu laboratório.")
        if target.unit_id != source.unit_id or target.category.behavior != source.category.behavior:
            raise ValidationError("O equipamento de destino precisa ter a mesma unidade e tipo.")
    quantity = validate_quantity(source, parse_quantity(quantity))
    if quantity > compute_balances(source)["available"]:
        raise ValidationError("Quantidade maior que o disponível no laboratório de origem.")
    transfer = TransferRequest.objects.create(
        source_equipment=source,
        destination_laboratory=destination,
        target_equipment=target,
        quantity=quantity,
        justification=justification.strip(),
        requested_by=actor,
    )
    events.publish("inventory.transfer_requested", transfer=transfer, actor=actor)
    return transfer


def _next_code(base):
    code, suffix = base, 1
    while Equipment.objects.filter(code__iexact=code).exists():
        suffix += 1
        code = f"{base}-{suffix}"
    return code


@transaction.atomic
def decide_transfer(actor, transfer, *, approve: bool, approved_quantity=None, reason=""):
    transfer = TransferRequest.objects.select_for_update().get(pk=transfer.pk)
    if transfer.status != RequestStatus.PENDING:
        raise ValidationError("Esta transferência já foi decidida.")
    if not policies.can_decide_transfer(actor, transfer):
        raise PermissionDenied("Somente o professor do laboratório de origem decide.")

    if approve:
        source = transfer.source_equipment
        quantity = (
            transfer.quantity
            if approved_quantity in (None, "")
            else validate_quantity(source, parse_quantity(approved_quantity))
        )
        if quantity > transfer.quantity:
            raise ValidationError("A quantidade aprovada não pode superar a solicitada.")
        if quantity < transfer.quantity and not reason.strip():
            raise ValidationError("Justifique a aprovação parcial.")
        reference = f"Transferência #{transfer.pk}"
        record_movement(actor, source, MovementKind.TRANSFER_OUT, quantity, reference=reference)
        target = transfer.target_equipment
        if target is None:
            target = Equipment.objects.create(
                laboratory=transfer.destination_laboratory,
                code=_next_code(f"{source.code}-{transfer.destination_laboratory.pk}"),
                name=source.name,
                category=source.category,
                unit=source.unit,
                description=source.description,
                kit_contents=source.kit_contents,
                patrimony=source.patrimony,
                min_stock=source.min_stock,
                photo=source.photo,
            )
            transfer.target_equipment = target
        record_movement(actor, target, MovementKind.TRANSFER_IN, quantity, reference=reference)
        transfer.approved_quantity = quantity
        transfer.status = RequestStatus.APPROVED
    else:
        if not reason.strip():
            raise ValidationError("Informe o motivo da recusa.")
        transfer.status = RequestStatus.REJECTED

    transfer.decided_by = actor
    transfer.decided_at = timezone.now()
    transfer.decision_reason = reason.strip()
    transfer.save()
    events.publish("inventory.transfer_decided", transfer=transfer, actor=actor)
    return transfer


# ---------------------------------------------------------------------------
# Importação por planilha (seção 7.6)
# ---------------------------------------------------------------------------
@transaction.atomic
def import_equipment(actor, laboratory, rows):
    """Cadastra de uma vez as linhas já validadas (tudo ou nada)."""
    if not policies.can_import(actor, laboratory):
        raise PermissionDenied("Somente o professor responsável importa o inventário.")
    created = []
    for row in rows:
        data = {k: row.get(k) for k in EDITABLE_FIELDS}
        created.append(_apply_create(actor, laboratory, _serialize(data), row["quantity"]))
    return created


def describe_change(change) -> list[tuple[str, str]]:
    """Resumo legível de uma alteração pendente, para a decisão do professor.

    Na edição, lista apenas o que muda (valor atual → proposto).
    """
    payload = change.payload
    if change.kind == ChangeKind.STOCK:
        lines = [
            ("Movimentação", MovementKind(payload["movement"]).label),
            ("Quantidade", f"{payload['quantity']} {change.equipment.unit.symbol}"),
        ]
        if payload.get("note"):
            lines.append(("Observação", payload["note"]))
        return lines

    def display(field, value):
        if value in (None, ""):
            return "—"
        if field == "category":
            return str(EquipmentCategory.objects.filter(pk=value).first() or value)
        if field == "unit":
            return str(UnitOfMeasure.objects.filter(pk=value).first() or value)
        return str(value)

    lines = []
    for field in EDITABLE_FIELDS:
        label = Equipment._meta.get_field(field).verbose_name.capitalize()
        new = display(field, payload.get(field))
        if change.kind == ChangeKind.UPDATE:
            current = getattr(
                change.equipment, f"{field}_id" if field in ("category", "unit") else field
            )
            old = display(field, current if not isinstance(current, Decimal) else str(current))
            if old != new:
                lines.append((label, f"{old} → {new}"))
        elif new != "—":
            lines.append((label, new))
    if change.kind == ChangeKind.CREATE and payload.get("initial_quantity"):
        lines.append(("Quantidade inicial", payload["initial_quantity"]))
    if change.photo:
        lines.append(("Foto", "nova foto enviada"))
    return lines


@transaction.atomic
def expire_stale_transfers(now=None) -> int:
    """Transferências sem decisão em 120h expiram (seção 7.7)."""
    from datetime import timedelta

    from django.conf import settings

    now = now or timezone.now()
    limit = now - timedelta(hours=settings.WORKFLOW_EXPIRATION_HOURS)
    stale = TransferRequest.objects.select_for_update().filter(
        status=RequestStatus.PENDING, created_at__lte=limit
    )
    count = 0
    for transfer in stale:
        transfer.status = RequestStatus.EXPIRED
        transfer.decided_at = now
        transfer.decision_reason = "Prazo de análise expirado."
        transfer.save()
        events.publish("inventory.transfer_decided", transfer=transfer, actor=None)
        count += 1
    return count
