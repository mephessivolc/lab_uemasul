"""Políticas de permissão ligadas a papéis e escopos (especificação, seções 5 e 6).

Toda verificação de "quem pode fazer o quê" passa por funções deste tipo,
reutilizadas por views, templates e testes. As regras de cada domínio
(inventário, empréstimos, reservas) ficam nos policies.py dos respectivos apps
e se apoiam nas funções daqui.

Princípios:
- Fora do escopo de uma atribuição, a pessoa é usuário comum.
- O ADM (superusuário ou atribuição SYSTEM_ADMIN) pode tudo.
- Cadeia de substituição: professor responsável → diretor de curso →
  diretor de centro (seção 5.3).
"""

from contextvars import ContextVar

from .models import Center, Course, Laboratory, Role, RoleAssignment

# ---------------------------------------------------------------------------
# Cache por requisição
#
# Uma página pode fazer dezenas de verificações de permissão (barra de
# navegação, listas, botões). Dentro de uma requisição, os papéis de cada
# usuário são lidos do banco uma única vez. Fora de requisições (rotinas,
# testes, shell) não há cache e cada verificação consulta o banco.
# ---------------------------------------------------------------------------
_request_cache: ContextVar[dict | None] = ContextVar("policy_cache", default=None)


class PolicyCacheMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _request_cache.set({})
        try:
            return self.get_response(request)
        finally:
            _request_cache.reset(token)


def clear_cache(*args, **kwargs):
    """Descarta o cache da requisição atual (papéis ou usuários alterados)."""
    cache = _request_cache.get()
    if cache is not None:
        cache.clear()


def _cached(key, compute):
    cache = _request_cache.get()
    if cache is None:
        return compute()
    if key not in cache:
        cache[key] = compute()
    return cache[key]


def _is_usable(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active)


def _assignments(user) -> list[tuple]:
    """Papéis ativos do usuário: (papel, centro_id, curso_id, laboratorio_id)."""
    return _cached(
        ("assignments", user.pk),
        lambda: list(
            RoleAssignment.objects.active()
            .filter(user=user)
            .values_list("role", "center_id", "course_id", "laboratory_id")
        ),
    )


def _pk(obj):
    return None if obj is None else obj.pk


# ---------------------------------------------------------------------------
# Papéis individuais
# ---------------------------------------------------------------------------
def is_system_admin(user) -> bool:
    if not _is_usable(user):
        return False
    if user.is_superuser:
        return True
    return any(row[0] == Role.SYSTEM_ADMIN for row in _assignments(user))


def has_role(user, role, *, center=None, course=None, laboratory=None) -> bool:
    if not _is_usable(user):
        return False
    wanted = (role, _pk(center), _pk(course), _pk(laboratory))
    return wanted in _assignments(user)


def has_role_anywhere(user, roles) -> bool:
    """Tem algum dos papéis indicados, em qualquer escopo?"""
    if not _is_usable(user):
        return False
    return any(row[0] in roles for row in _assignments(user))


def has_any_role(user) -> bool:
    """Verdadeiro se o usuário tem alguma função ativa em qualquer escopo."""
    return _is_usable(user) and bool(_assignments(user))


def is_center_director(user, center: Center) -> bool:
    return has_role(user, Role.CENTER_DIRECTOR, center=center)


def is_center_assistant(user, center: Center) -> bool:
    return has_role(user, Role.CENTER_ASSISTANT, center=center)


def is_course_director(user, course: Course) -> bool:
    return has_role(user, Role.COURSE_DIRECTOR, course=course)


def is_course_assistant(user, course: Course) -> bool:
    return has_role(user, Role.COURSE_ASSISTANT, course=course)


def is_lab_professor(user, laboratory: Laboratory) -> bool:
    return has_role(user, Role.LAB_PROFESSOR, laboratory=laboratory)


def is_lab_assistant(user, laboratory: Laboratory) -> bool:
    return has_role(user, Role.LAB_ASSISTANT, laboratory=laboratory)


def lab_has_professor(laboratory: Laboratory) -> bool:
    return _cached(
        ("lab_has_professor", laboratory.pk),
        lambda: RoleAssignment.objects.active()
        .filter(role=Role.LAB_PROFESSOR, laboratory=laboratory, user__is_active=True)
        .exists(),
    )


def course_has_director(course: Course) -> bool:
    return _cached(
        ("course_has_director", course.pk),
        lambda: RoleAssignment.objects.active()
        .filter(role=Role.COURSE_DIRECTOR, course=course, user__is_active=True)
        .exists(),
    )


# ---------------------------------------------------------------------------
# Composições usadas pelos domínios
# ---------------------------------------------------------------------------
def can_act_as_lab_professor(
    user,
    laboratory: Laboratory,
    *,
    intervention_open: bool = False,
    allow_center_director: bool = True,
) -> bool:
    """Pode tomar uma decisão que cabe ao professor responsável do laboratório?

    - ADM e professores do laboratório: sempre.
    - Diretor de curso: se o laboratório não tem professor ou se o prazo da
      etapa já abriu a intervenção (`intervention_open`, seção 10.1).
    - Diretor de centro: nas mesmas condições, e somente se o curso também não
      tiver diretor. Algumas ações o excluem da cadeia
      (`allow_center_director=False`, ex.: transferências, seção 7.7).
    """
    if not _is_usable(user):
        return False
    if is_system_admin(user) or is_lab_professor(user, laboratory):
        return True

    substitution_allowed = intervention_open or not lab_has_professor(laboratory)
    if not substitution_allowed:
        return False

    course = laboratory.course
    if is_course_director(user, course):
        return True
    if allow_center_director and not course_has_director(course):
        return is_center_director(user, course.center)
    return False


def can_act_as_lab_assistant(user, laboratory: Laboratory) -> bool:
    """Tarefas operacionais de equipamento (bolsista de laboratório).

    O professor responsável tem todas as permissões do bolsista (seção 5.2), e
    quem o substitui num laboratório sem professor também (seção 5.3).
    """
    if not _is_usable(user):
        return False
    return is_lab_assistant(user, laboratory) or can_act_as_lab_professor(user, laboratory)


def can_handle_lab_bookings(user, laboratory: Laboratory) -> bool:
    """Registrar/recusar reservas do laboratório (Fase 2)."""
    if not _is_usable(user):
        return False
    course = laboratory.course
    return (
        is_system_admin(user)
        or is_course_assistant(user, course)
        or is_center_assistant(user, course.center)
    )


# ---------------------------------------------------------------------------
# Organização e atribuição de papéis
# ---------------------------------------------------------------------------
def can_manage_organization(user) -> bool:
    """Criar, editar e inativar centros, cursos e laboratórios."""
    return is_system_admin(user)


def can_assign_role(
    actor,
    role: str,
    *,
    center: Center | None = None,
    course: Course | None = None,
    laboratory: Laboratory | None = None,
) -> bool:
    """Quem atribui e retira cada papel (seção 5.2 e matriz da seção 6)."""
    if not _is_usable(actor):
        return False
    if is_system_admin(actor):
        return True

    match role:
        case Role.SYSTEM_ADMIN | Role.CENTER_DIRECTOR:
            return False
        case Role.CENTER_ASSISTANT:
            return center is not None and is_center_director(actor, center)
        case Role.COURSE_DIRECTOR | Role.COURSE_ASSISTANT:
            return course is not None and is_center_director(actor, course.center)
        case Role.LAB_PROFESSOR:
            return laboratory is not None and is_center_director(actor, laboratory.center)
        case Role.LAB_ASSISTANT:
            return laboratory is not None and can_act_as_lab_professor(actor, laboratory)
    return False


def can_end_assignment(actor, assignment: RoleAssignment) -> bool:
    return can_assign_role(
        actor,
        assignment.role,
        center=assignment.center,
        course=assignment.course,
        laboratory=assignment.laboratory,
    )
