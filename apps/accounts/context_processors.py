from django.utils.functional import SimpleLazyObject

from apps.audit.views import visible_logs
from apps.organization.policies import is_system_admin

from . import policies


def navigation(request):
    """Permissões usadas pela barra de navegação (calculadas só se usadas)."""

    def build():
        user = request.user
        if not user.is_authenticated:
            return {}
        return {
            "can_confirm_registrations": policies.can_confirm_registration(user),
            "can_register_users": policies.can_register_user(user),
            "is_admin": is_system_admin(user),
            "can_view_audit": visible_logs(user) is not None,
        }

    return {"nav": SimpleLazyObject(build)}
