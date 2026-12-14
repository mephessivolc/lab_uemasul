"""Permissões do inventário (matriz da seção 6, bloco "Inventário")."""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.organization import policies as org
from apps.organization.models import Laboratory


def intervention_open(created_at) -> bool:
    """O prazo da etapa já permite que o substituto intervenha? (seção 10.1)"""
    return timezone.now() - created_at >= timedelta(hours=settings.WORKFLOW_INTERVENTION_HOURS)


def can_view_location(user, laboratory) -> bool:
    """Localização só para a equipe do laboratório e o ADM (seção 7.6)."""
    return org.can_act_as_lab_assistant(user, laboratory)


def can_view_details(user) -> bool:
    return bool(user and user.is_authenticated)


def can_view_records(user, laboratory) -> bool:
    """Saldos detalhados e histórico de movimentações (mesmo escopo dos relatórios)."""
    if org.can_act_as_lab_assistant(user, laboratory):
        return True
    course = laboratory.course
    return org.is_course_director(user, course) or org.is_center_director(user, course.center)


def applies_directly(user, laboratory) -> bool:
    """Alterações de quem pode decidir como professor têm efeito imediato."""
    return org.can_act_as_lab_professor(user, laboratory)


def can_manage_equipment(user, laboratory) -> bool:
    """Cadastrar, editar e movimentar (o bolsista gera alteração pendente)."""
    return org.is_lab_assistant(user, laboratory) or applies_directly(user, laboratory)


def can_deactivate(user, laboratory) -> bool:
    """Inativar e dar baixa definitiva: professor (ou substituto) e ADM."""
    return applies_directly(user, laboratory)


def can_decide_change(user, change) -> bool:
    return org.can_act_as_lab_professor(
        user, change.laboratory, intervention_open=intervention_open(change.created_at)
    )


def can_request_transfer(user, destination: Laboratory) -> bool:
    """Somente professores responsáveis, para o próprio laboratório (seção 7.7)."""
    return org.is_system_admin(user) or org.is_lab_professor(user, destination)


def can_decide_transfer(user, transfer) -> bool:
    """Professor do laboratório de origem; o diretor de centro não participa."""
    return org.can_act_as_lab_professor(
        user,
        transfer.source_laboratory,
        intervention_open=intervention_open(transfer.created_at),
        allow_center_director=False,
    )


def can_import(user, laboratory) -> bool:
    return org.is_system_admin(user) or org.is_lab_professor(user, laboratory)


def managed_laboratories(user):
    """Laboratórios em que o usuário pode cadastrar ou movimentar equipamentos."""
    if not (user and user.is_authenticated):
        return Laboratory.objects.none()
    labs = Laboratory.objects.active().select_related("course__center")
    return [lab for lab in labs if can_manage_equipment(user, lab)]


def professor_laboratories(user):
    labs = Laboratory.objects.active().select_related("course__center")
    return [lab for lab in labs if can_request_transfer(user, lab)]
