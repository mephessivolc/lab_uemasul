"""Regras de negócio dos empréstimos (seção 8).

Cada transição trava o pedido no banco (quem age primeiro assume a etapa),
confere estado de origem e permissão, grava o histórico e publica um evento
para notificações e auditoria.
"""

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.accounts import services as account_services
from apps.core import events
from apps.inventory.models import Equipment, MovementKind
from apps.inventory.services import parse_quantity, record_movement, validate_quantity

from . import policies, terms
from .models import (
    COMMITTED_STATUSES,
    OPEN_STATUSES,
    BlockOrigin,
    LabLoan,
    LoanItem,
    LoanRequest,
    LoanStatus,
    LoanTransition,
    Occurrence,
    SignedTerm,
    UsageType,
    UserBlock,
)

ZERO = Decimal("0")


# ---------------------------------------------------------------------------
# Utilitários internos
# ---------------------------------------------------------------------------
def _lock(lab_loan) -> LabLoan:
    return (
        LabLoan.objects.select_for_update()
        .select_related("request__requester", "laboratory")
        .get(pk=lab_loan.pk)
    )


def _require_status(lab_loan, *allowed):
    if lab_loan.status not in allowed:
        raise ValidationError(
            f"Ação indisponível: o pedido está “{lab_loan.get_status_display()}”."
        )


def _transition(lab_loan, to_status, actor, justification=""):
    LoanTransition.objects.create(
        lab_loan=lab_loan,
        from_status=lab_loan.status,
        to_status=to_status,
        actor=actor,
        justification=justification.strip(),
    )
    lab_loan.status = to_status
    lab_loan.stage_started_at = timezone.now()
    lab_loan.save()


def _reference(lab_loan):
    return f"Pedido #{lab_loan.pk}"


def _release_committed(lab_loan, actor):
    """Devolve ao disponível o que foi comprometido na verificação."""
    if lab_loan.status not in COMMITTED_STATUSES:
        return
    for item in lab_loan.items.select_related("equipment__unit"):
        if item.quantity > 0:
            record_movement(
                actor or lab_loan.request.requester,
                item.equipment,
                MovementKind.RELEASE,
                item.quantity,
                reference=_reference(lab_loan),
            )


def _close(lab_loan, to_status, actor, justification, event):
    _release_committed(lab_loan, actor)
    _transition(lab_loan, to_status, actor, justification)
    events.publish(event, lab_loan=lab_loan, actor=actor, reason=justification)


# ---------------------------------------------------------------------------
# Requisição
# ---------------------------------------------------------------------------
@transaction.atomic
def create_request(actor, *, items, usage_type, purpose, due_date, longer_period_note=""):
    """Cria a requisição e um pedido por laboratório (seção 8.1).

    `items` é uma lista de pares (equipamento, quantidade).
    """
    if not policies.can_request(actor):
        raise PermissionDenied(
            "Você está impedido de fazer novas requisições até regularizar a sua situação."
        )
    if not items:
        raise ValidationError("Inclua pelo menos um equipamento.")
    if usage_type not in UsageType.values:
        raise ValidationError("Tipo de uso inválido.")
    if not purpose.strip():
        raise ValidationError("Informe a finalidade.")
    today = timezone.localdate()
    if due_date < today:
        raise ValidationError("A data de devolução não pode ser anterior a hoje.")
    if due_date > today + timedelta(days=settings.LOAN_MAX_DAYS):
        raise ValidationError(
            f"O prazo máximo é de {settings.LOAN_MAX_DAYS} dias. Se precisar de mais tempo, "
            "explique no campo próprio: o professor pode ampliar o prazo na aprovação."
        )

    by_lab: dict = {}
    for equipment, quantity in items:
        equipment = Equipment.objects.select_related("laboratory", "unit").get(pk=equipment.pk)
        if not (equipment.is_active and equipment.laboratory.is_active):
            raise ValidationError(f"{equipment.name} não está disponível para empréstimo.")
        quantity = validate_quantity(equipment, parse_quantity(quantity))
        lab_items = by_lab.setdefault(equipment.laboratory, {})
        lab_items[equipment] = lab_items.get(equipment, ZERO) + quantity

    loan_request = LoanRequest.objects.create(
        requester=actor,
        usage_type=usage_type,
        purpose=purpose.strip(),
        proposed_due_date=due_date,
        longer_period_note=longer_period_note.strip(),
    )
    for laboratory, lab_items in by_lab.items():
        lab_loan = LabLoan.objects.create(
            request=loan_request, laboratory=laboratory, due_date=due_date
        )
        LoanItem.objects.bulk_create(
            LoanItem(lab_loan=lab_loan, equipment=equipment, requested_quantity=quantity)
            for equipment, quantity in lab_items.items()
        )
        LoanTransition.objects.create(
            lab_loan=lab_loan, from_status="", to_status=LoanStatus.REQUESTED, actor=actor
        )
        events.publish("loan.requested", lab_loan=lab_loan, actor=actor)
    return loan_request


# ---------------------------------------------------------------------------
# Etapas
# ---------------------------------------------------------------------------
@transaction.atomic
def verify(actor, lab_loan):
    """Bolsista confirma a disponibilidade; a quantidade fica comprometida."""
    lab_loan = _lock(lab_loan)
    _require_status(lab_loan, LoanStatus.REQUESTED)
    if not policies.can_operate(actor, lab_loan):
        raise PermissionDenied("Somente a equipe do laboratório verifica a disponibilidade.")
    now = timezone.now()
    for item in lab_loan.items.select_related("equipment__unit"):
        try:
            record_movement(
                actor,
                item.equipment,
                MovementKind.COMMIT,
                item.requested_quantity,
                reference=_reference(lab_loan),
            )
        except ValidationError as error:
            raise ValidationError(
                f"{item.equipment.name}: disponibilidade insuficiente. "
                "Reprove o pedido informando o motivo."
            ) from error
    Equipment.objects.filter(pk__in=lab_loan.items.values("equipment")).update(last_verified_at=now)
    _transition(lab_loan, LoanStatus.VERIFIED, actor)
    events.publish("loan.verified", lab_loan=lab_loan, actor=actor)
    return lab_loan


@transaction.atomic
def approve(actor, lab_loan, *, quantities=None, due_date=None, justification=""):
    """Professor aprova, total ou parcialmente, e pode ajustar a data (seção 8.3)."""
    lab_loan = _lock(lab_loan)
    _require_status(lab_loan, LoanStatus.VERIFIED)
    if not policies.can_approve(actor, lab_loan):
        raise PermissionDenied("Somente o professor responsável aprova pedidos.")
    quantities = quantities or {}
    items = list(lab_loan.items.select_related("equipment__unit"))

    changed = False
    approved = {}
    for item in items:
        value = quantities.get(item.pk, item.requested_quantity)
        value = parse_quantity(value)
        if value < 0 or value > item.requested_quantity:
            raise ValidationError(
                f"{item.equipment.name}: aprove entre 0 e {item.requested_quantity}."
            )
        if value > 0:
            validate_quantity(item.equipment, value)
        changed |= value != item.requested_quantity
        approved[item] = value
    if not any(value > 0 for value in approved.values()):
        raise ValidationError("Nenhum item aprovado. Para recusar o pedido, use “Reprovar”.")

    new_due = due_date or lab_loan.due_date
    if new_due < timezone.localdate():
        raise ValidationError("A data de devolução não pode ser anterior a hoje.")
    changed |= new_due != lab_loan.due_date
    if changed and not justification.strip():
        raise ValidationError(
            "Justifique a alteração de quantidades ou de data: o requerente receberá o motivo."
        )

    for item, value in approved.items():
        difference = item.requested_quantity - value
        if difference > 0:
            record_movement(
                actor,
                item.equipment,
                MovementKind.RELEASE,
                difference,
                reference=_reference(lab_loan),
            )
        item.approved_quantity = value
        item.save(update_fields=["approved_quantity"])

    lab_loan.due_date = new_due
    lab_loan.term_code = terms.new_term_code(lab_loan)
    _transition(lab_loan, LoanStatus.APPROVED, actor, justification)
    events.publish("loan.approved", lab_loan=lab_loan, actor=actor, reason=justification)
    return lab_loan


@transaction.atomic
def reject(actor, lab_loan, *, reason):
    lab_loan = _lock(lab_loan)
    _require_status(lab_loan, LoanStatus.REQUESTED, LoanStatus.VERIFIED, LoanStatus.APPROVED)
    if not policies.can_reject(actor, lab_loan):
        raise PermissionDenied("Você não pode reprovar este pedido nesta etapa.")
    if not reason.strip():
        raise ValidationError("Informe o motivo da reprovação.")
    _close(lab_loan, LoanStatus.REJECTED, actor, reason, "loan.rejected")
    return lab_loan


@transaction.atomic
def separate(actor, lab_loan, *, confirm_registration=False):
    """Bolsista separa o material. Exige cadastro confirmado (seção 4.3)."""
    lab_loan = _lock(lab_loan)
    _require_status(lab_loan, LoanStatus.APPROVED)
    if not policies.can_operate(actor, lab_loan):
        raise PermissionDenied("Somente a equipe do laboratório separa o material.")
    requester = lab_loan.request.requester
    registration_confirmed_now = False
    if not requester.is_confirmed:
        if not confirm_registration:
            raise ValidationError(
                "O cadastro do requerente ainda não foi confirmado. Confira os dados e confirme."
            )
        account_services.confirm_registration(actor, requester)
        registration_confirmed_now = True
    _transition(lab_loan, LoanStatus.READY_FOR_PICKUP, actor)
    events.publish(
        "loan.ready",
        lab_loan=lab_loan,
        actor=actor,
        registration_confirmed_now=registration_confirmed_now,
    )
    return lab_loan


@transaction.atomic
def upload_signed_term(actor, lab_loan, uploaded):
    lab_loan = _lock(lab_loan)
    if not policies.can_upload_term(actor, lab_loan):
        raise PermissionDenied("O termo assinado é enviado pelo requerente, antes da retirada.")
    data = terms.validate_signed_pdf(uploaded, lab_loan)
    signed = SignedTerm(lab_loan=lab_loan, uploaded_by=actor)
    signed.file.save(f"{lab_loan.term_code}.pdf", ContentFile(data), save=False)
    signed.save()
    events.publish("loan.term_uploaded", lab_loan=lab_loan, actor=actor)
    return signed


@transaction.atomic
def check_out(actor, lab_loan):
    """Registra a retirada. Só com o termo assinado enviado (seção 8.4)."""
    lab_loan = _lock(lab_loan)
    _require_status(lab_loan, LoanStatus.READY_FOR_PICKUP)
    if not policies.can_operate(actor, lab_loan):
        raise PermissionDenied("Somente a equipe do laboratório registra a retirada.")
    if not lab_loan.signed_terms.exists():
        raise ValidationError("A retirada só é liberada após o envio do termo assinado.")
    for item in lab_loan.items.select_related("equipment__category", "equipment__unit"):
        if item.quantity <= 0:
            continue
        kind = MovementKind.CONSUMPTION if item.equipment.is_consumable else MovementKind.CHECKOUT
        record_movement(actor, item.equipment, kind, item.quantity, reference=_reference(lab_loan))
    lab_loan.picked_up_at = timezone.now()
    _transition(lab_loan, LoanStatus.CHECKED_OUT, actor)
    events.publish("loan.checked_out", lab_loan=lab_loan, actor=actor)
    return lab_loan


@transaction.atomic
def register_return(actor, lab_loan, *, results=None, occurrence_description=""):
    """Devolução de todos os itens de uma vez, com verificação do estado (seção 8.3).

    `results` mapeia o id do item para {"damaged", "missing", "incomplete", "note"}.
    Dano, falta ou kit incompleto geram ocorrência e bloqueio (seção 8.5).
    """
    lab_loan = _lock(lab_loan)
    _require_status(lab_loan, LoanStatus.CHECKED_OUT)
    if not policies.can_operate(actor, lab_loan):
        raise PermissionDenied("Somente a equipe do laboratório registra a devolução.")
    results = results or {}
    reference = _reference(lab_loan)
    problems = []

    for item in lab_loan.items.select_related("equipment__category", "equipment__unit"):
        equipment = item.equipment
        if item.quantity <= 0 or equipment.is_consumable:
            continue
        data = results.get(item.pk, {})
        damaged = parse_quantity(data.get("damaged") or 0)
        missing = parse_quantity(data.get("missing") or 0)
        incomplete = parse_quantity(data.get("incomplete") or 0)
        if min(damaged, missing, incomplete) < 0:
            raise ValidationError("As quantidades não podem ser negativas.")
        if damaged + missing > item.quantity:
            raise ValidationError(
                f"{equipment.name}: danificados + faltantes passam do emprestado."
            )
        if incomplete and not equipment.is_kit:
            raise ValidationError(f"{equipment.name} não é kit.")
        if incomplete > item.quantity - damaged - missing:
            raise ValidationError(f"{equipment.name}: kits incompletos passam do devolvido.")

        record_movement(actor, equipment, MovementKind.RETURN, item.quantity, reference=reference)
        if damaged:
            record_movement(actor, equipment, MovementKind.DAMAGE, damaged, reference=reference)
        if missing:
            record_movement(
                actor,
                equipment,
                MovementKind.ADJUSTMENT_DECREASE,
                missing,
                note=f"Não devolvido ({reference}).",
                reference=reference,
            )
        if incomplete:
            record_movement(
                actor, equipment, MovementKind.KIT_INCOMPLETE, incomplete, reference=reference
            )
        item.damaged_quantity = damaged
        item.missing_quantity = missing
        item.incomplete_kits = incomplete
        item.return_note = (data.get("note") or "").strip()
        item.save()
        if damaged or missing or incomplete:
            problems.append(item)

    if problems and not occurrence_description.strip():
        raise ValidationError("Descreva a ocorrência (dano, falta ou kit incompleto).")

    lab_loan.returned_at = timezone.now()
    _transition(lab_loan, LoanStatus.RETURNED, actor)
    requester = lab_loan.request.requester

    if problems:
        occurrence = Occurrence.objects.create(
            lab_loan=lab_loan, description=occurrence_description.strip(), registered_by=actor
        )
        block = UserBlock.objects.create(
            user=requester,
            origin=BlockOrigin.OCCURRENCE,
            laboratory=lab_loan.laboratory,
            lab_loan=lab_loan,
            occurrence=occurrence,
        )
        events.publish("loan.occurrence", lab_loan=lab_loan, occurrence=occurrence, actor=actor)
        apply_block_effects(block)

    _release_overdue_blocks(requester, actor)
    events.publish("loan.returned", lab_loan=lab_loan, actor=actor, with_occurrence=bool(problems))
    return lab_loan


@transaction.atomic
def withdraw(actor, lab_loan, *, reason=""):
    """O requerente desiste do pedido, até a retirada (seção 8.3)."""
    lab_loan = _lock(lab_loan)
    if not policies.can_withdraw(actor, lab_loan):
        raise PermissionDenied("Só é possível desistir do próprio pedido, antes da retirada.")
    text = "Desistência do requerente." + (f" {reason.strip()}" if reason.strip() else "")
    _close(lab_loan, LoanStatus.CANCELED, actor, text, "loan.withdrawn")
    return lab_loan


# ---------------------------------------------------------------------------
# Bloqueios (seção 4.7)
# ---------------------------------------------------------------------------
def apply_block_effects(block):
    """Cancela tudo o que o usuário tem em andamento (empréstimos ainda não
    retirados; na Fase 2, também as reservas futuras)."""
    events.publish("user.blocked", block=block)
    open_loans = LabLoan.objects.filter(
        request__requester=block.user, status__in=OPEN_STATUSES
    ).select_for_update()
    for lab_loan in open_loans:
        _close(
            lab_loan,
            LoanStatus.CANCELED,
            None,
            f"Cancelado automaticamente: requerente bloqueado ({block.get_origin_display()}).",
            "loan.canceled",
        )


def _release_overdue_blocks(user, actor):
    if LabLoan.objects.overdue().filter(request__requester=user).exists():
        return
    now = timezone.now()
    for block in UserBlock.objects.active().filter(user=user, origin=BlockOrigin.OVERDUE):
        block.released_at = now
        block.released_by = actor
        block.release_memo = "Liberado automaticamente: devolução registrada."
        block.save()
        events.publish("user.unblocked", block=block, actor=actor)


@transaction.atomic
def release_block(actor, block, *, memo):
    """Liberação do bloqueio por ocorrência, com memorando (seção 4.7)."""
    block = UserBlock.objects.select_for_update().get(pk=block.pk)
    if not block.is_active:
        raise ValidationError("Este bloqueio já foi liberado.")
    if block.origin != BlockOrigin.OCCURRENCE:
        raise ValidationError("Bloqueio por atraso é liberado automaticamente na devolução.")
    if not policies.can_release_block(actor, block):
        raise PermissionDenied("Somente o professor do laboratório da ocorrência libera.")
    if not memo.strip():
        raise ValidationError("O memorando explicativo é obrigatório.")
    block.released_at = timezone.now()
    block.released_by = actor
    block.release_memo = memo.strip()
    block.save()
    events.publish("user.unblocked", block=block, actor=actor)
    return block


# ---------------------------------------------------------------------------
# Rotinas automáticas (executadas periodicamente; seção 10)
# ---------------------------------------------------------------------------
@transaction.atomic
def expire_stale(now=None) -> int:
    """Expira pedidos parados: análise sem decisão (120h) e pedido não retirado."""
    now = now or timezone.now()
    analysis_limit = now - timedelta(hours=settings.WORKFLOW_EXPIRATION_HOURS)
    pickup_limit = now - timedelta(days=settings.LOAN_PICKUP_DAYS)
    stale = LabLoan.objects.select_for_update().filter(
        status__in=(LoanStatus.REQUESTED, LoanStatus.VERIFIED), stage_started_at__lte=analysis_limit
    ) | LabLoan.objects.select_for_update().filter(
        status=LoanStatus.READY_FOR_PICKUP, stage_started_at__lte=pickup_limit
    )
    count = 0
    for lab_loan in stale:
        reason = (
            "Prazo de análise expirado."
            if lab_loan.status != LoanStatus.READY_FOR_PICKUP
            else "Material não retirado no prazo."
        )
        _close(lab_loan, LoanStatus.EXPIRED, None, reason, "loan.expired")
        count += 1
    return count


@transaction.atomic
def register_overdue_blocks(today=None) -> int:
    """Registra o bloqueio de quem passou do prazo de devolução e aplica seus efeitos."""
    created = 0
    for lab_loan in LabLoan.objects.overdue(today).select_related("request__requester"):
        exists = (
            UserBlock.objects.active()
            .filter(lab_loan=lab_loan, origin=BlockOrigin.OVERDUE)
            .exists()
        )
        if exists:
            continue
        block = UserBlock.objects.create(
            user=lab_loan.request.requester,
            origin=BlockOrigin.OVERDUE,
            laboratory=lab_loan.laboratory,
            lab_loan=lab_loan,
        )
        apply_block_effects(block)
        created += 1
    return created
