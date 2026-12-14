from django.utils.functional import SimpleLazyObject

from apps.organization.models import Laboratory
from apps.organization.policies import can_act_as_lab_assistant

from . import cart


def loans(request):
    def build():
        user = request.user
        if not user.is_authenticated:
            return {}
        labs = Laboratory.objects.active().select_related("course__center")
        return {
            "cart_count": cart.count(request),
            "is_lab_staff": any(can_act_as_lab_assistant(user, lab) for lab in labs),
        }

    return {"loans_nav": SimpleLazyObject(build)}
