from django import template
from django.db.models import Q

from apps.core.models import ReasonTemplate

register = template.Library()


@register.inclusion_tag("core/includes/reason_picker.html")
def reason_picker(kind, target, laboratory=None, suffix=None):
    """Lista de motivos padrão que preenche o campo indicado (seção 9).

    O texto continua editável: o que fica gravado é o que for enviado.
    """
    reasons = ReasonTemplate.objects.active().filter(kind=kind)
    reasons = reasons.filter(Q(laboratory__isnull=True) | Q(laboratory=laboratory))
    if suffix is not None:
        target = f"{target}-{suffix}"
    return {"reasons": reasons, "target": target}
