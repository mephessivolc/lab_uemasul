from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def qty(value, unit=None):
    """Formata uma quantidade no padrão brasileiro, com as casas da unidade.

    Uso: {{ saldo|qty:equipamento.unit }} → "1,5" ou "10".
    """
    if value in (None, ""):
        return "—"
    number = Decimal(str(value))
    places = getattr(unit, "decimal_places", 3)
    text = f"{number:,.{places}f}"
    if places:
        text = text.rstrip("0").rstrip(".") if "." in text else text
    text = text.replace(",", "X").replace(".", ",").replace("X", ".")
    return text


@register.filter
def get_item(mapping, key):
    return mapping.get(key) if mapping else None
