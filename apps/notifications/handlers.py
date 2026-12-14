"""Assinantes dos eventos de domínio: decidem quem recebe cada e-mail (seção 11.1).

O requerente não é avisado a cada etapa, apenas do resultado final (pronto
para retirada) e de reprovação, expiração, cancelamento, bloqueio e atraso.
"""

from django.urls import reverse

from apps.core import events

from . import recipients as to
from .services import absolute_url, notify


def _loan_context(lab_loan, **extra):
    return {
        "lab_loan": lab_loan,
        "requester": lab_loan.request.requester,
        "loan_request": lab_loan.request,
        "laboratory": lab_loan.laboratory,
        "items": list(lab_loan.items.select_related("equipment__unit")),
        "url": absolute_url(reverse("loans:detail", args=[lab_loan.pk])),
        **extra,
    }


def _title(lab_loan):
    return f"pedido #{lab_loan.pk} — {lab_loan.laboratory}"


# ---------------------------------------------------------------------------
# Empréstimos
# ---------------------------------------------------------------------------
def loan_requested(event, lab_loan, **_):
    notify(
        event,
        to.operators(lab_loan.laboratory),
        f"Novo {_title(lab_loan)}: verificar disponibilidade",
        "loan_requested",
        _loan_context(lab_loan),
    )


def loan_verified(event, lab_loan, **_):
    notify(
        event,
        to.deciders(lab_loan.laboratory),
        f"Aprovação pendente: {_title(lab_loan)}",
        "loan_verified",
        _loan_context(lab_loan),
    )


def loan_approved(event, lab_loan, reason="", **_):
    notify(
        event,
        to.operators(lab_loan.laboratory),
        f"Aprovado: {_title(lab_loan)} — separar material",
        "loan_approved",
        _loan_context(lab_loan, reason=reason),
    )


def loan_ready(event, lab_loan, registration_confirmed_now=False, **_):
    approval = lab_loan.transitions.filter(to_status="APPROVED").last()
    notify(
        event,
        [lab_loan.request.requester],
        f"Seu {_title(lab_loan)} foi aprovado",
        "loan_ready",
        _loan_context(
            lab_loan,
            adjustment=approval.justification if approval else "",
            term_url=absolute_url(reverse("loans:term_pdf", args=[lab_loan.pk])),
            registration_confirmed_now=registration_confirmed_now,
        ),
    )


def loan_rejected(event, lab_loan, reason="", **_):
    lab = lab_loan.laboratory
    context = _loan_context(lab_loan, reason=reason)
    notify(
        event,
        [lab_loan.request.requester],
        f"Seu {_title(lab_loan)} não foi aprovado",
        "loan_rejected_requester",
        context,
    )
    notify(
        event,
        to.lab_team(lab),
        f"Reprovado: {_title(lab_loan)}",
        "loan_closed_team",
        {**context, "outcome": "reprovado"},
    )


def loan_expired(event, lab_loan, reason="", **_):
    context = _loan_context(lab_loan, reason=reason)
    notify(
        event,
        [lab_loan.request.requester],
        f"Seu {_title(lab_loan)} expirou",
        "loan_expired_requester",
        context,
    )
    notify(
        event,
        to.lab_team(lab_loan.laboratory),
        f"Expirado: {_title(lab_loan)}",
        "loan_closed_team",
        {**context, "outcome": "expirado"},
    )


def loan_canceled(event, lab_loan, reason="", **_):
    notify(
        event,
        to.lab_team(lab_loan.laboratory),
        f"Cancelado: {_title(lab_loan)}",
        "loan_closed_team",
        _loan_context(lab_loan, reason=reason, outcome="cancelado"),
    )


def loan_withdrawn(event, lab_loan, reason="", **_):
    notify(
        event,
        to.operators(lab_loan.laboratory),
        f"Desistência: {_title(lab_loan)}",
        "loan_closed_team",
        _loan_context(lab_loan, reason=reason, outcome="cancelado pelo requerente"),
    )


def term_uploaded(event, lab_loan, **_):
    notify(
        event,
        to.operators(lab_loan.laboratory),
        f"Termo assinado recebido: {_title(lab_loan)}",
        "loan_term_uploaded",
        _loan_context(lab_loan),
    )


def loan_occurrence(event, lab_loan, occurrence, **_):
    notify(
        event,
        to.deciders(lab_loan.laboratory),
        f"Ocorrência na devolução: {_title(lab_loan)}",
        "loan_occurrence",
        _loan_context(lab_loan, occurrence=occurrence),
    )


# ---------------------------------------------------------------------------
# Bloqueios
# ---------------------------------------------------------------------------
def user_blocked(event, block, **_):
    context = {"block": block, "url": absolute_url(reverse("loans:my_loans"))}
    notify(event, [block.user], "Novas requisições suspensas", "user_blocked", context)
    notify(
        event,
        to.deciders(block.laboratory),
        f"Usuário bloqueado: {block.user.full_name}",
        "user_blocked_team",
        {**context, "url": absolute_url(reverse("loans:blocks"))},
    )


def user_unblocked(event, block, **_):
    notify(event, [block.user], "Requisições liberadas", "user_unblocked", {"block": block})


# ---------------------------------------------------------------------------
# Inventário
# ---------------------------------------------------------------------------
def change_requested(event, change, **_):
    notify(
        event,
        to.deciders(change.laboratory),
        f"Alteração de equipamento pendente — {change.laboratory}",
        "inventory_change_requested",
        {"change": change, "url": absolute_url(reverse("inventory:pending_changes"))},
    )


def change_decided(event, change, **_):
    notify(
        event,
        [change.requested_by],
        f"Alteração {change.get_status_display().lower()}: {change.get_kind_display().lower()}",
        "inventory_change_decided",
        {"change": change},
    )


def transfer_requested(event, transfer, **_):
    lab = transfer.source_equipment.laboratory
    notify(
        event,
        to.deciders(lab, allow_center_director=False),
        f"Transferência solicitada — {transfer.source_equipment.name}",
        "inventory_transfer_requested",
        {"transfer": transfer, "url": absolute_url(reverse("inventory:transfers"))},
    )


def transfer_decided(event, transfer, **_):
    context = {"transfer": transfer}
    notify(
        event,
        [transfer.requested_by],
        f"Transferência {transfer.get_status_display().lower()} — {transfer.source_equipment.name}",
        "inventory_transfer_decided",
        context,
    )
    if transfer.status == "APPROVED":
        team = to.operators(transfer.source_equipment.laboratory) + to.operators(
            transfer.destination_laboratory
        )
        notify(
            event,
            team,
            f"Transferência aprovada: combinar a entrega — {transfer.source_equipment.name}",
            "inventory_transfer_delivery",
            context,
        )


def low_stock(event, equipment, available, **_):
    notify(
        event,
        to.lab_team(equipment.laboratory),
        f"Estoque baixo: {equipment.name}",
        "inventory_low_stock",
        {
            "equipment": equipment,
            "available": available,
            "url": absolute_url(reverse("inventory:detail", args=[equipment.pk])),
        },
    )


HANDLERS = {
    "loan.requested": loan_requested,
    "loan.verified": loan_verified,
    "loan.approved": loan_approved,
    "loan.ready": loan_ready,
    "loan.rejected": loan_rejected,
    "loan.expired": loan_expired,
    "loan.canceled": loan_canceled,
    "loan.withdrawn": loan_withdrawn,
    "loan.term_uploaded": term_uploaded,
    "loan.occurrence": loan_occurrence,
    "user.blocked": user_blocked,
    "user.unblocked": user_unblocked,
    "inventory.change_requested": change_requested,
    "inventory.change_decided": change_decided,
    "inventory.transfer_requested": transfer_requested,
    "inventory.transfer_decided": transfer_decided,
    "inventory.low_stock": low_stock,
}


def register():
    for event, handler in HANDLERS.items():
        events.subscribe(event, handler)
