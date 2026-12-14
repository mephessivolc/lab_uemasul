"""Regras de negócio da organização. Views e painel chamam estas funções."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import policies
from .models import ROLE_SCOPE, Role, RoleAssignment, Scope


def validate_scope(role, center=None, course=None, laboratory=None):
    expected = ROLE_SCOPE.get(role)
    if expected is None:
        raise ValidationError("Papel inválido.")
    given = {
        Scope.CENTER: center,
        Scope.COURSE: course,
        Scope.LABORATORY: laboratory,
    }
    missing = expected != Scope.GLOBAL and given[expected] is None
    extra = [scope for scope, obj in given.items() if obj is not None and scope != expected]
    if missing or extra:
        label = Scope(expected).label.lower()
        if expected == Scope.GLOBAL:
            raise ValidationError(f"O papel {Role(role).label} não tem escopo.")
        raise ValidationError(f"O papel {Role(role).label} exige apenas um(a) {label}.")

    # A unidade (e as unidades acima dela) precisam estar ativas.
    chain = []
    if laboratory is not None:
        chain = [laboratory, laboratory.course, laboratory.course.center]
    elif course is not None:
        chain = [course, course.center]
    elif center is not None:
        chain = [center]
    for unit in chain:
        if not unit.is_active:
            raise ValidationError(
                f"{unit._meta.verbose_name.capitalize()} “{unit}” está inativo(a)."
            )


@transaction.atomic
def assign_role(actor, user, role, *, center=None, course=None, laboratory=None):
    """Atribui um papel a um usuário dentro de um escopo.

    Atribuir um papel também confirma o cadastro do usuário, caso ainda esteja
    pendente: quem atribui a função responde pelo vínculo (seção 4.3).
    """
    validate_scope(role, center, course, laboratory)
    if not policies.can_assign_role(
        actor, role, center=center, course=course, laboratory=laboratory
    ):
        raise PermissionDenied("Você não tem permissão para atribuir este papel neste escopo.")
    if not user.is_active:
        raise ValidationError("Não é possível atribuir papéis a um usuário inativo.")

    assignment = RoleAssignment(
        user=user,
        role=role,
        center=center,
        course=course,
        laboratory=laboratory,
        assigned_by=actor,
    )
    assignment.full_clean()
    try:
        with transaction.atomic():
            assignment.save()
    except IntegrityError as error:  # corrida entre duas atribuições simultâneas
        raise ValidationError("Esta atribuição conflita com outra já existente.") from error

    if not user.is_confirmed:
        user.is_confirmed = True
        user.confirmed_at = timezone.now()
        user.confirmed_by = actor
        user.save(update_fields=["is_confirmed", "confirmed_at", "confirmed_by"])
    return assignment


@transaction.atomic
def end_assignment(actor, assignment, *, reason=""):
    """Encerra uma atribuição. O registro permanece no histórico."""
    assignment = RoleAssignment.objects.select_for_update().get(pk=assignment.pk)
    if not assignment.is_active:
        raise ValidationError("Esta atribuição já está encerrada.")
    if not policies.can_end_assignment(actor, assignment):
        raise PermissionDenied("Você não tem permissão para encerrar esta atribuição.")
    assignment.ended_at = timezone.now()
    assignment.ended_by = actor
    assignment.end_reason = reason.strip()
    assignment.save(update_fields=["ended_at", "ended_by", "end_reason", "updated_at"])
    return assignment
