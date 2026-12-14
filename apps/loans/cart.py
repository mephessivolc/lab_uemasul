"""Carrinho da requisição, guardado na sessão até o envio."""

from decimal import Decimal

from django.core.exceptions import ValidationError

from apps.inventory.models import EMPTY_BALANCES, Equipment, balances_for
from apps.inventory.services import parse_quantity, validate_quantity

SESSION_KEY = "loan_cart"


def _data(request) -> dict:
    return request.session.get(SESSION_KEY, {})


def _save(request, data):
    request.session[SESSION_KEY] = data


def add(request, equipment, quantity) -> Decimal:
    quantity = validate_quantity(equipment, parse_quantity(quantity))
    data = _data(request)
    key = str(equipment.pk)
    total = Decimal(data.get(key, "0")) + quantity
    data[key] = str(total)
    _save(request, data)
    return total


def set_quantity(request, equipment, quantity):
    data = _data(request)
    quantity = parse_quantity(quantity)
    if quantity <= 0:
        data.pop(str(equipment.pk), None)
    else:
        data[str(equipment.pk)] = str(validate_quantity(equipment, quantity))
    _save(request, data)


def remove(request, equipment_id):
    data = _data(request)
    data.pop(str(equipment_id), None)
    _save(request, data)


def clear(request):
    request.session.pop(SESSION_KEY, None)


def count(request) -> int:
    return len(_data(request))


def lines(request):
    """Itens do carrinho, agrupados por laboratório, com o disponível atual."""
    data = _data(request)
    equipment = {
        eq.pk: eq
        for eq in Equipment.objects.active()
        .filter(pk__in=[int(pk) for pk in data])
        .select_related("laboratory__course", "unit", "category")
    }
    balances = balances_for(equipment)
    groups: dict = {}
    for pk, quantity in data.items():
        eq = equipment.get(int(pk))
        if eq is None:
            continue
        available = balances.get(eq.pk, EMPTY_BALANCES)["available"]
        groups.setdefault(eq.laboratory, []).append(
            {
                "equipment": eq,
                "quantity": Decimal(quantity),
                "available": available,
                "exceeds": Decimal(quantity) > available,
            }
        )
    return groups


def items_for_request(request):
    result = []
    for group in lines(request).values():
        result.extend((line["equipment"], line["quantity"]) for line in group)
    if not result:
        raise ValidationError("O carrinho está vazio.")
    return result
