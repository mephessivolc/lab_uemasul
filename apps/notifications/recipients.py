"""Quem recebe cada aviso, seguindo papéis e a cadeia de substituição."""

from apps.organization.models import Role, RoleAssignment


def _users(**filters):
    assignments = RoleAssignment.objects.active().filter(user__is_active=True, **filters)
    return [a.user for a in assignments.select_related("user")]


def lab_assistants(lab):
    return _users(role=Role.LAB_ASSISTANT, laboratory=lab)


def lab_professors(lab):
    return _users(role=Role.LAB_PROFESSOR, laboratory=lab)


def substitutes(lab, *, allow_center_director=True):
    """Diretor de curso; sem ele, o diretor de centro (seção 5.3)."""
    course_directors = _users(role=Role.COURSE_DIRECTOR, course=lab.course)
    if course_directors or not allow_center_director:
        return course_directors
    return _users(role=Role.CENTER_DIRECTOR, center=lab.course.center)


def deciders(lab, **kwargs):
    """Quem decide pelo laboratório: professores ou, sem eles, o substituto."""
    return lab_professors(lab) or substitutes(lab, **kwargs)


def operators(lab):
    """Quem opera o laboratório: bolsistas ou, sem eles, quem decide."""
    return lab_assistants(lab) or deciders(lab)


def lab_team(lab):
    return operators(lab) + deciders(lab)
