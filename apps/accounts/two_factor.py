"""Verificação em duas etapas com aplicativo autenticador (TOTP).

O código de 6 dígitos muda a cada 30 segundos. Aceita-se o intervalo atual e
os vizinhos (tolerância de relógio), e cada intervalo só pode ser usado uma vez.
Os códigos de recuperação são de uso único e guardados apenas como hash.
"""

import hashlib
import io
import secrets
import time

import pyotp
import qrcode
import qrcode.image.svg
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from . import login_policies
from .models import RecoveryCode, TwoFactorDevice

RECOVERY_CODES = 10
_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sem 0/O e 1/I


# ---------------------------------------------------------------------------
# Consultas
# ---------------------------------------------------------------------------
def current_device(user):
    return TwoFactorDevice.objects.filter(user=user, disabled_at__isnull=True).first()


def is_enabled(user) -> bool:
    device = current_device(user)
    return bool(device and device.is_active)


def login_requirement(user) -> str | None:
    """O que falta para concluir um login com senha: "verify", "setup" ou None."""
    if is_enabled(user):
        return "verify"
    if login_policies.requires_two_factor(user):
        return "setup"
    return None


def provisioning_uri(device) -> str:
    return pyotp.TOTP(device.secret).provisioning_uri(
        name=device.user.email, issuer_name=settings.TWO_FACTOR_ISSUER
    )


def qr_code_svg(device) -> str:
    image = qrcode.make(provisioning_uri(device), image_factory=qrcode.image.svg.SvgPathImage)
    buffer = io.BytesIO()
    image.save(buffer)
    return buffer.getvalue().decode()


def unused_recovery_codes(user) -> int:
    device = current_device(user)
    if not device:
        return 0
    return device.recovery_codes.filter(used_at__isnull=True, revoked_at__isnull=True).count()


# ---------------------------------------------------------------------------
# Ativação e desativação
# ---------------------------------------------------------------------------
@transaction.atomic
def start_setup(user):
    """Cria (ou reaproveita) o dispositivo pendente de confirmação."""
    device = current_device(user)
    if device and device.is_active:
        raise ValidationError("A verificação em duas etapas já está ativa.")
    if device is None:
        device = TwoFactorDevice.objects.create(user=user, secret=pyotp.random_base32())
    return device


def _hash(code: str) -> str:
    normalized = code.replace("-", "").replace(" ", "").upper()
    return hashlib.sha256(normalized.encode()).hexdigest()


def _new_recovery_codes(device) -> list[str]:
    now = timezone.now()
    device.recovery_codes.filter(used_at__isnull=True, revoked_at__isnull=True).update(
        revoked_at=now
    )
    codes = []
    for _ in range(RECOVERY_CODES):
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    RecoveryCode.objects.bulk_create(
        RecoveryCode(device=device, code_hash=_hash(code)) for code in codes
    )
    return codes


def _match_totp(device, code: str) -> int | None:
    """Retorna o intervalo (step) correspondente ao código, ou None."""
    code = code.strip().replace(" ", "")
    if not (code.isdigit() and len(code) == 6):
        return None
    totp = pyotp.TOTP(device.secret)
    current_step = int(time.time()) // totp.interval
    for step in (current_step - 1, current_step, current_step + 1):
        if secrets.compare_digest(totp.generate_otp(step), code):
            return step
    return None


@transaction.atomic
def confirm_setup(user, code: str) -> list[str]:
    """Confirma com o primeiro código do aplicativo e gera os códigos de recuperação."""
    device = (
        TwoFactorDevice.objects.select_for_update()
        .filter(user=user, disabled_at__isnull=True, confirmed_at__isnull=True)
        .first()
    )
    if device is None:
        raise ValidationError("Não há ativação em andamento. Comece novamente.")
    step = _match_totp(device, code)
    if step is None:
        raise ValidationError("Código inválido. Confira o horário do celular e tente de novo.")
    device.confirmed_at = timezone.now()
    device.last_used_step = step
    device.save(update_fields=["confirmed_at", "last_used_step"])
    return _new_recovery_codes(device)


@transaction.atomic
def verify(user, code: str) -> bool:
    """Confere um código do aplicativo ou um código de recuperação (uso único)."""
    device = (
        TwoFactorDevice.objects.select_for_update()
        .filter(user=user, disabled_at__isnull=True, confirmed_at__isnull=False)
        .first()
    )
    if device is None:
        return False

    step = _match_totp(device, code)
    if step is not None:
        if device.last_used_step is not None and step <= device.last_used_step:
            return False  # código já utilizado
        device.last_used_step = step
        device.save(update_fields=["last_used_step"])
        return True

    recovery = device.recovery_codes.filter(
        code_hash=_hash(code), used_at__isnull=True, revoked_at__isnull=True
    ).first()
    if recovery is not None:
        recovery.used_at = timezone.now()
        recovery.save(update_fields=["used_at"])
        return True
    return False


@transaction.atomic
def regenerate_recovery_codes(user) -> list[str]:
    device = current_device(user)
    if not (device and device.is_active):
        raise ValidationError("A verificação em duas etapas não está ativa.")
    return _new_recovery_codes(device)


@transaction.atomic
def disable(user):
    """Desativa a verificação, mantendo o registro como histórico."""
    if login_policies.requires_two_factor(user):
        raise PermissionDenied(
            "A verificação em duas etapas é obrigatória para o seu papel e não pode ser desativada."
        )
    device = current_device(user)
    if device is None:
        return
    now = timezone.now()
    device.recovery_codes.filter(used_at__isnull=True, revoked_at__isnull=True).update(
        revoked_at=now
    )
    device.disabled_at = now
    device.save(update_fields=["disabled_at"])
