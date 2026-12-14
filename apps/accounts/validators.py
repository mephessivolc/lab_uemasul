"""Validação e normalização de documentos brasileiros."""

import re

from django.core.exceptions import ValidationError

_NON_DIGITS = re.compile(r"\D")


def only_digits(value: str) -> str:
    return _NON_DIGITS.sub("", value or "")


def is_valid_cpf(value: str) -> bool:
    """Confere o tamanho e os dois dígitos verificadores do CPF."""
    cpf = only_digits(value)
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False
    for position in (9, 10):
        total = sum(int(cpf[i]) * (position + 1 - i) for i in range(position))
        digit = (total * 10) % 11 % 10
        if digit != int(cpf[position]):
            return False
    return True


def validate_cpf(value: str) -> None:
    if not is_valid_cpf(value):
        raise ValidationError("CPF inválido.", code="invalid_cpf")


def format_cpf(value: str) -> str:
    cpf = only_digits(value)
    if len(cpf) != 11:
        return value
    return f"{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}"


def mask_cpf(value: str) -> str:
    """Exibição mascarada (LGPD): ***.456.789-** ."""
    cpf = only_digits(value)
    if len(cpf) != 11:
        return "***"
    return f"***.{cpf[3:6]}.{cpf[6:9]}-**"


def validate_phone(value: str) -> None:
    """Telefone brasileiro com DDD: 10 (fixo) ou 11 (celular) dígitos."""
    phone = only_digits(value)
    if len(phone) not in (10, 11) or phone[0] == "0":
        raise ValidationError(
            "Informe o telefone com DDD, por exemplo (99) 98888-7777.", code="invalid_phone"
        )


def format_phone(value: str) -> str:
    phone = only_digits(value)
    if len(phone) == 11:
        return f"({phone[:2]}) {phone[2:7]}-{phone[7:]}"
    if len(phone) == 10:
        return f"({phone[:2]}) {phone[2:6]}-{phone[6:]}"
    return value


def validate_username_format(value: str) -> None:
    """Sem uso desde a remoção do username (versão 1.8 da especificação).

    Mantida porque migrações antigas fazem referência a ela.

    O username precisava ter ao menos uma letra e não podia conter "@".

    Evita ambiguidade no login, que aceita e-mail, CPF ou username no mesmo
    campo: um username só com números poderia ser confundido com um CPF.
    """
    if "@" in value:
        raise ValidationError("O username não pode conter “@”.", code="username_at")
    if not any(char.isalpha() for char in value):
        raise ValidationError(
            "O username precisa ter pelo menos uma letra.", code="username_letter"
        )
