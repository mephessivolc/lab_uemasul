"""Permissões dos empréstimos (matriz da seção 6, bloco "Empréstimos")."""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.organization import policies as org

from .models import LoanStatus, UserBlock


def is_blocked(user) -> bool:
    """Bloqueio ativo (ocorrência ou atraso já registrado) ou empréstimo vencido.

    O atraso vale a partir do dia seguinte à data de devolução, mesmo antes de
    a rotina automática registrar o bloqueio (seção 4.7).
    """
    from .models import LabLoan

    if UserBlock.objects.active().filter(user=user).exists():
        return True
    return LabLoan.objects.overdue().filter(request__requester=user).exists()


def can_request(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active and not is_blocked(user))


def _stage_open_for_substitute(lab_loan) -> bool:
    elapsed = timezone.now() - lab_loan.stage_started_at
    return elapsed >= timedelta(hours=settings.WORKFLOW_INTERVENTION_HOURS)


def can_operate(user, lab_loan) -> bool:
    """Tarefas do bolsista de laboratório: verificar, separar, retirada e devolução.

    O professor tem todas as permissões do bolsista (seção 5.2).
    """
    return org.can_act_as_lab_assistant(user, lab_loan.laboratory)


def can_approve(user, lab_loan) -> bool:
    """Decisão do professor, com substituição a partir de 72h na etapa (seção 10.1)."""
    return org.can_act_as_lab_professor(
        user, lab_loan.laboratory, intervention_open=_stage_open_for_substitute(lab_loan)
    )


def can_reject(user, lab_loan) -> bool:
    """Reprovar é possível até a aprovação, por quem responde pela etapa atual."""
    if lab_loan.status == LoanStatus.REQUESTED:
        return can_operate(user, lab_loan)
    if lab_loan.status == LoanStatus.VERIFIED:
        return can_approve(user, lab_loan)
    if lab_loan.status == LoanStatus.APPROVED:
        return can_operate(user, lab_loan) or can_approve(user, lab_loan)
    return False


def can_set_long_due_date(user, lab_loan) -> bool:
    return can_approve(user, lab_loan)


def can_view(user, lab_loan) -> bool:
    if not (user and user.is_authenticated):
        return False
    if lab_loan.request.requester_id == user.pk:
        return True
    lab = lab_loan.laboratory
    if org.can_act_as_lab_assistant(user, lab) or can_approve(user, lab_loan):
        return True
    return org.is_course_director(user, lab.course) or org.is_center_director(
        user, lab.course.center
    )


def can_withdraw(user, lab_loan) -> bool:
    return lab_loan.request.requester_id == user.pk and lab_loan.status in (
        LoanStatus.REQUESTED,
        LoanStatus.VERIFIED,
        LoanStatus.APPROVED,
        LoanStatus.READY_FOR_PICKUP,
    )


def can_upload_term(user, lab_loan) -> bool:
    return lab_loan.request.requester_id == user.pk and lab_loan.status in (
        LoanStatus.APPROVED,
        LoanStatus.READY_FOR_PICKUP,
    )


def can_view_term(user, lab_loan) -> bool:
    if lab_loan.request.requester_id == user.pk:
        return True
    return org.can_act_as_lab_assistant(user, lab_loan.laboratory)


def can_release_block(user, block) -> bool:
    """Liberação de bloqueio por ocorrência: professor do laboratório (ou substituto)."""
    return org.can_act_as_lab_professor(user, block.laboratory)
