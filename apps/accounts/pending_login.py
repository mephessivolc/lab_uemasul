"""Login em andamento: senha já conferida, falta a verificação em duas etapas.

Nada é considerado "logado" até a segunda etapa ser concluída. O estado fica
na sessão por poucos minutos e é descartado após erros demais.
"""

import time

from django.conf import settings
from django.contrib.auth import login

from .models import User

SESSION_KEY = "pending_login"


def start(request, user, *, next_url: str, requirement: str) -> None:
    request.session[SESSION_KEY] = {
        "user_id": user.pk,
        "backend": getattr(user, "backend", "apps.accounts.authentication.IdentifierBackend"),
        "next": next_url,
        "requirement": requirement,
        "created": time.time(),
        "failures": 0,
    }


def get(request):
    """Retorna (usuário, dados) do login pendente, ou (None, None)."""
    data = request.session.get(SESSION_KEY)
    if not data:
        return None, None
    expired = time.time() - data["created"] > settings.TWO_FACTOR_PENDING_MINUTES * 60
    user = User.objects.filter(pk=data["user_id"], is_active=True).first()
    if expired or user is None:
        clear(request)
        return None, None
    return user, data


def register_failure(request) -> bool:
    """Conta um código errado. Retorna False quando o login pendente é descartado."""
    data = request.session.get(SESSION_KEY)
    if not data:
        return False
    data["failures"] += 1
    if data["failures"] >= settings.TWO_FACTOR_MAX_FAILURES:
        clear(request)
        return False
    request.session[SESSION_KEY] = data
    return True


def complete(request, user) -> str:
    """Conclui o login e devolve o endereço para onde seguir."""
    data = request.session.get(SESSION_KEY) or {}
    next_url = data.get("next") or settings.LOGIN_REDIRECT_URL
    clear(request)
    login(request, user, backend=data.get("backend"))
    return next_url


def clear(request) -> None:
    request.session.pop(SESSION_KEY, None)
