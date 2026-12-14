import logging

from django.conf import settings

from .ratelimit import hit, identity, too_many_requests

logger = logging.getLogger("apps.security")


class SecurityHeadersMiddleware:
    """Cabeçalhos de segurança complementares aos do Django."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault("Permissions-Policy", settings.PERMISSIONS_POLICY)
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        return response


class RateLimitMiddleware:
    """Limite geral por usuário (ou IP, sem login): bem acima do uso humano.

    Quem atualiza a página sem parar, ou um programa disparando requisições,
    recebe uma página pedindo para aguardar. Arquivos estáticos e a
    verificação de saúde ficam de fora.
    """

    WINDOW = 60

    def __init__(self, get_response):
        self.get_response = get_response
        prefixes = (
            "/" + settings.STATIC_URL.lstrip("/"),
            "/" + settings.MEDIA_URL.lstrip("/"),
            "/saude/",
        )
        self.exempt = tuple(prefix for prefix in prefixes if prefix != "/")

    def __call__(self, request):
        if settings.RATE_LIMIT_ENABLED and not request.path.startswith(self.exempt):
            ident = identity(request)
            if not hit("global", ident, settings.RATE_LIMIT_PER_MINUTE, self.WINDOW):
                logger.warning("Limite geral atingido por %s em %s", ident, request.path)
                return too_many_requests(request, self.WINDOW)
        return self.get_response(request)
