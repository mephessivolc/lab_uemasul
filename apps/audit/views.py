from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.views.generic import ListView

from apps.organization import policies
from apps.organization.models import Role
from apps.organization.policies import is_system_admin

from .models import AuditLog
from .tracking import TRACKED


def visible_logs(user):
    """ADM vê tudo; diretores veem o seu centro/curso; professores, o seu laboratório.

    Retorna None quando o usuário não tem acesso à auditoria. Usa os papéis já
    carregados na requisição (sem consultas extras a cada página).
    """
    if is_system_admin(user):
        return AuditLog.objects.all()
    if not (user and user.is_authenticated):
        return None
    rows = policies._assignments(user)
    centers = [center for role, center, _, _ in rows if role == Role.CENTER_DIRECTOR]
    courses = [course for role, _, course, _ in rows if role == Role.COURSE_DIRECTOR]
    labs = [lab for role, _, _, lab in rows if role == Role.LAB_PROFESSOR]
    if not (centers or courses or labs):
        return None
    return AuditLog.objects.filter(
        Q(center_id__in=centers) | Q(course_id__in=courses) | Q(laboratory_id__in=labs)
    )


class AuditLogListView(LoginRequiredMixin, ListView):
    template_name = "audit/log_list.html"
    context_object_name = "logs"
    paginate_by = 50

    def get_queryset(self):
        queryset = visible_logs(self.request.user)
        if queryset is None:
            raise PermissionDenied
        params = self.request.GET
        if params.get("tipo"):
            queryset = queryset.filter(content_type_id=params["tipo"])
        if params.get("de"):
            queryset = queryset.filter(created_at__date__gte=params["de"])
        if params.get("ate"):
            queryset = queryset.filter(created_at__date__lte=params["ate"])
        if params.get("q"):
            queryset = queryset.filter(object_repr__icontains=params["q"].strip())
        return queryset.select_related("actor", "content_type", "laboratory")

    def get_context_data(self, **kwargs):
        types = [
            ContentType.objects.get_by_natural_key(*label.lower().split(".")) for label in TRACKED
        ]
        return {**super().get_context_data(**kwargs), "types": types}
