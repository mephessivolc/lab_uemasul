"""Exigências de login por papel (seção 4.2).

A exigência vale para quem tem o papel em qualquer escopo. Com mais de um
papel, vale a política mais restritiva.
"""

from django.conf import settings

from apps.organization.models import Role, RoleAssignment

from .models import LoginPolicy


def _roles(user) -> set[str]:
    if not (user and user.pk and user.is_active):
        return set()
    roles = set(RoleAssignment.objects.active().filter(user=user).values_list("role", flat=True))
    if user.is_superuser:
        roles.add(Role.SYSTEM_ADMIN)
    return roles


def _policies(user):
    roles = _roles(user)
    if not roles:
        return LoginPolicy.objects.none()
    return LoginPolicy.objects.filter(role__in=roles)


def requires_google(user) -> bool:
    """Só é aplicada se o login com Google estiver configurado; caso contrário
    ninguém ficaria sem acesso (ex.: o ADM antes de a TI liberar o Google)."""
    if not settings.GOOGLE_LOGIN_ENABLED:
        return False
    return _policies(user).filter(require_google=True).exists()


def requires_two_factor(user) -> bool:
    return _policies(user).filter(require_two_factor=True).exists()
