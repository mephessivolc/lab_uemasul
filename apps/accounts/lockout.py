"""Bloqueio temporário de login por excesso de tentativas (seção 4.2).

Regras (configuráveis em settings):
- LOGIN_MAX_FAILURES falhas para a mesma identificação dentro de
  LOGIN_LOCKOUT_MINUTES bloqueiam novas tentativas para ela;
- LOGIN_MAX_FAILURES_PER_IP falhas vindas do mesmo IP no mesmo período
  bloqueiam o IP (dificulta testar muitas contas a partir de uma máquina).
Um login bem-sucedido zera a contagem da identificação.
"""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import LoginAttempt
from .validators import is_valid_cpf, only_digits


def normalize_identifier(identifier: str) -> str:
    value = (identifier or "").strip()
    if "@" in value:
        return value.lower()
    if set(value) <= set("0123456789.-") and is_valid_cpf(value):
        return only_digits(value)
    return value.lower()


def client_ip(request) -> str | None:
    if request is None:
        return None
    if getattr(settings, "TRUST_X_FORWARDED_FOR", False):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def _window_start():
    return timezone.now() - timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)


def _unlock_time(failures):
    """Instante em que a mais antiga das falhas que causam o bloqueio expira."""
    return failures[-1].created_at + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)


def locked_until(identifier: str, ip: str | None):
    """Retorna até quando o login está bloqueado, ou None se estiver liberado."""
    key = normalize_identifier(identifier)
    start = _window_start()

    last_success = (
        LoginAttempt.objects.filter(identifier=key, succeeded=True, created_at__gte=start)
        .order_by("-created_at")
        .values_list("created_at", flat=True)
        .first()
    )
    by_identifier = LoginAttempt.objects.filter(
        identifier=key, succeeded=False, created_at__gte=last_success or start
    )
    limit = settings.LOGIN_MAX_FAILURES
    failures = list(by_identifier.order_by("-created_at")[:limit])
    if len(failures) >= limit:
        return _unlock_time(failures)

    if ip:
        ip_limit = settings.LOGIN_MAX_FAILURES_PER_IP
        ip_failures = list(
            LoginAttempt.objects.filter(
                ip_address=ip, succeeded=False, created_at__gte=start
            ).order_by("-created_at")[:ip_limit]
        )
        if len(ip_failures) >= ip_limit:
            return _unlock_time(ip_failures)
    return None


def record_attempt(identifier: str, ip: str | None, *, succeeded: bool) -> None:
    LoginAttempt.objects.create(
        identifier=normalize_identifier(identifier)[:255], ip_address=ip, succeeded=succeeded
    )
