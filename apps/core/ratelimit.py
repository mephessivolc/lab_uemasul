"""Limites de requisições por janela de tempo (proteção contra abuso).

Os contadores ficam no cache de cada processo do servidor. Com vários
processos, o limite efetivo é aproximado; a barreira principal contra
ataques volumosos deve ser o servidor web (Nginx) da hospedagem.
"""

import logging
import time
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.shortcuts import render

logger = logging.getLogger("apps.security")


def client_ip(request):
    from apps.accounts.lockout import client_ip as _client_ip

    return _client_ip(request) or "desconhecido"


def identity(request, key="user"):
    """Usuário logado (pelo id) ou, sem login, o endereço IP."""
    user = getattr(request, "user", None)
    if key == "user" and user is not None and user.is_authenticated:
        return f"u{user.pk}"
    return f"ip{client_ip(request)}"


def hit(name: str, ident: str, limit: int, window: int) -> bool:
    """Conta uma requisição. Retorna False quando o limite foi ultrapassado."""
    bucket = int(time.time() // window)
    key = f"rl:{name}:{ident}:{window}:{bucket}"
    if cache.add(key, 1, timeout=window + 5):
        return True
    try:
        count = cache.incr(key)
    except ValueError:  # a chave expirou entre o add e o incr
        cache.set(key, 1, timeout=window + 5)
        count = 1
    return count <= limit


def too_many_requests(request, window: int):
    response = render(request, "429.html", {"wait_seconds": window}, status=429)
    response["Retry-After"] = str(window)
    return response


def rate_limit(name: str, *, limit: int, window: int, key="user", methods=("POST",)):
    """Limite específico para uma view (ex.: autocadastro, envio de arquivos).

    Uso em views baseadas em classe:
        @method_decorator(rate_limit("signup", limit=5, window=3600, key="ip"), name="dispatch")
    """

    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if settings.RATE_LIMIT_ENABLED and request.method in methods:
                ident = identity(request, key)
                if not hit(name, ident, limit, window):
                    logger.warning("Limite '%s' atingido por %s em %s", name, ident, request.path)
                    return too_many_requests(request, window)
            return view(request, *args, **kwargs)

        return wrapped

    return decorator
