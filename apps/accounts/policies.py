"""Permissões sobre cadastros de usuários (matriz da seção 6, bloco "Cadastro")."""

from apps.organization.models import Role
from apps.organization.policies import has_any_role, has_role_anywhere, is_system_admin


def can_confirm_registration(actor) -> bool:
    """Qualquer pessoa com função ativa (professor, bolsista, diretor) ou o ADM."""
    return is_system_admin(actor) or has_any_role(actor)


def can_register_user(actor) -> bool:
    """Cadastrar usuário já confirmado: professor, bolsista de laboratório e ADM."""
    if is_system_admin(actor):
        return True
    return has_role_anywhere(actor, (Role.LAB_PROFESSOR, Role.LAB_ASSISTANT))


def can_edit_user_data(actor, target) -> bool:
    """Cada um edita o próprio cadastro; somente o ADM edita o de outra pessoa."""
    if not (actor and actor.is_authenticated and actor.is_active):
        return False
    return actor.pk == target.pk or is_system_admin(actor)


def can_deactivate_user(actor, target) -> bool:
    return is_system_admin(actor) and actor.pk != target.pk
