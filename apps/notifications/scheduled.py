"""Rotinas automáticas (seção 10): lembretes, expirações, atrasos e reenvio.

Idempotentes: podem rodar a cada poucos minutos sem repetir avisos, pois cada
lembrete é registrado com uma chave única (ReminderLog).
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.inventory import services as inventory_services
from apps.inventory.models import EquipmentChangeRequest, RequestStatus, TransferRequest
from apps.loans import services as loan_services
from apps.loans.models import LabLoan, LoanStatus

from . import recipients as to
from .handlers import _loan_context
from .models import ReminderLog
from .services import absolute_url, deliver_pending, notify

logger = logging.getLogger(__name__)


def _once(key: str) -> bool:
    """Registra a chave; retorna False se o lembrete já foi enviado."""
    try:
        with transaction.atomic():
            ReminderLog.objects.create(key=key[:200])
    except IntegrityError:
        return False
    return True


def _hours_since(moment, now):
    return (now - moment).total_seconds() / 3600


def _stage_reminders(now, *, key, started_at, first, second, context, template="reminder_stage"):
    """Lembrete em 48h (primeiros destinatários) e em 72h (com os substitutos)."""
    elapsed = _hours_since(started_at, now)
    sent = 0
    for hours, users, extra in (
        (settings.WORKFLOW_REMINDER_HOURS, first, {}),
        (
            settings.WORKFLOW_INTERVENTION_HOURS,
            second,
            {"intervention": context.get("intervention")},
        ),
    ):
        if elapsed >= hours and _once(f"{key}:{started_at.isoformat()}:{hours}h"):
            notify(
                "reminder.stage",
                users,
                f"Lembrete: {context['subject']}",
                template,
                {**context, **extra, "hours": hours},
            )
            sent += 1
    return sent


def loan_stage_reminders(now) -> int:
    sent = 0
    stalled = LabLoan.objects.filter(
        status__in=(LoanStatus.REQUESTED, LoanStatus.VERIFIED)
    ).select_related("laboratory__course__center", "request__requester")
    for lab_loan in stalled:
        lab = lab_loan.laboratory
        base = {
            "what": f"o pedido #{lab_loan.pk} ({lab})",
            "url": absolute_url(reverse("loans:detail", args=[lab_loan.pk])),
            "expires": settings.WORKFLOW_EXPIRATION_HOURS,
        }
        if lab_loan.status == LoanStatus.REQUESTED:
            context = {
                **base,
                "action": "a verificação de disponibilidade",
                "subject": f"verificar o pedido #{lab_loan.pk}",
                "intervention": "o professor responsável também pode fazer a verificação.",
            }
            first, second = to.operators(lab), to.operators(lab) + to.deciders(lab)
        else:
            context = {
                **base,
                "action": "a decisão do professor",
                "subject": f"aprovar o pedido #{lab_loan.pk}",
                "intervention": "o diretor de curso também pode decidir.",
            }
            first, second = to.deciders(lab), to.deciders(lab) + to.substitutes(lab)
        sent += _stage_reminders(
            now,
            key=f"loan:{lab_loan.pk}:{lab_loan.status}",
            started_at=lab_loan.stage_started_at,
            first=first,
            second=second,
            context=context,
        )
    return sent


def change_reminders(now) -> int:
    sent = 0
    for change in EquipmentChangeRequest.objects.filter(
        status=RequestStatus.PENDING
    ).select_related("laboratory__course__center"):
        lab = change.laboratory
        context = {
            "what": f"a alteração de equipamento “{change}” ({lab})",
            "action": "a decisão do professor",
            "subject": f"alteração de equipamento pendente ({lab})",
            "intervention": "o diretor de curso também pode decidir.",
            "url": absolute_url(reverse("inventory:pending_changes")),
            "expires": None,
        }
        sent += _stage_reminders(
            now,
            key=f"change:{change.pk}",
            started_at=change.created_at,
            first=to.deciders(lab),
            second=to.deciders(lab) + to.substitutes(lab),
            context=context,
        )
    return sent


def transfer_reminders(now) -> int:
    sent = 0
    for transfer in TransferRequest.objects.filter(status=RequestStatus.PENDING).select_related(
        "source_equipment__laboratory__course__center"
    ):
        lab = transfer.source_equipment.laboratory
        deciders = to.deciders(lab, allow_center_director=False)
        context = {
            "what": f"a transferência de {transfer.source_equipment.name} para "
            f"{transfer.destination_laboratory}",
            "action": "a decisão do professor do laboratório de origem",
            "subject": f"transferência pendente ({transfer.source_equipment.name})",
            "intervention": "o diretor de curso também pode decidir.",
            "url": absolute_url(reverse("inventory:transfers")),
            "expires": settings.WORKFLOW_EXPIRATION_HOURS,
        }
        sent += _stage_reminders(
            now,
            key=f"transfer:{transfer.pk}",
            started_at=transfer.created_at,
            first=deciders,
            second=deciders + to.substitutes(lab, allow_center_director=False),
            context=context,
        )
    return sent


def due_reminders(today) -> int:
    """Lembrete antes do vencimento e avisos de atraso (seção 10.2)."""
    sent = 0
    due_soon = today + timedelta(days=settings.LOAN_DUE_REMINDER_DAYS)
    for lab_loan in LabLoan.objects.filter(status=LoanStatus.CHECKED_OUT, due_date=due_soon):
        if _once(f"due:{lab_loan.pk}:{lab_loan.due_date}"):
            notify(
                "reminder.due",
                [lab_loan.request.requester],
                f"Devolução em {lab_loan.due_date:%d/%m/%Y}: pedido #{lab_loan.pk}",
                "loan_due_soon",
                _loan_context(lab_loan),
            )
            sent += 1

    every = settings.LOAN_OVERDUE_REMINDER_EVERY_DAYS
    for lab_loan in LabLoan.objects.overdue(today).select_related(
        "laboratory", "request__requester"
    ):
        days = (today - lab_loan.due_date).days
        if (days - 1) % every == 0 and _once(f"overdue:{lab_loan.pk}:{today}"):
            users = [lab_loan.request.requester, *to.operators(lab_loan.laboratory)]
            notify(
                "reminder.overdue",
                users,
                f"Devolução em atraso: pedido #{lab_loan.pk}",
                "loan_overdue",
                _loan_context(lab_loan, days=days),
            )
            sent += 1
    return sent


def run_all(now=None) -> dict:
    """Executa todas as rotinas. Uma falha numa não impede as demais."""
    now = now or timezone.now()
    today = timezone.localdate(now)
    tasks = {
        "pedidos expirados": lambda: loan_services.expire_stale(now),
        "transferências expiradas": lambda: inventory_services.expire_stale_transfers(now),
        "bloqueios por atraso": lambda: loan_services.register_overdue_blocks(today),
        "lembretes de pedidos": lambda: loan_stage_reminders(now),
        "lembretes de alterações": lambda: change_reminders(now),
        "lembretes de transferências": lambda: transfer_reminders(now),
        "lembretes de devolução": lambda: due_reminders(today),
        "e-mails enviados": deliver_pending,
    }
    results = {}
    for name, task in tasks.items():
        try:
            results[name] = task()
        except Exception:  # noqa: BLE001 - registra e segue com as outras rotinas
            logger.exception("Falha na rotina automática: %s", name)
            results[name] = "erro"
    return results
