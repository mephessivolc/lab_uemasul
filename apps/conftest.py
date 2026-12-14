"""Cenário organizacional compartilhado pelos testes de todos os apps.

Estrutura (espelha o Centro de Ciências Exatas descrito na especificação):

    Centro A ─┬─ Física ─┬─ lab_fis_1  (professor + bolsista)
              │          └─ lab_fis_2  (sem professor)
              └─ Química ── lab_qui    (sem professor; curso sem diretor)
    Centro B ─── Curso B ── lab_b      (professor)
"""

from types import SimpleNamespace

import pytest

from apps.accounts.tests.factories import UserFactory
from apps.organization.models import Role
from apps.organization.tests.factories import (
    CenterFactory,
    CourseFactory,
    LaboratoryFactory,
    grant,
)


@pytest.fixture
def org(db):
    center_a = CenterFactory(name="Centro de Ciências Exatas", acronym="CCE")
    center_b = CenterFactory(name="Centro B", acronym="CB")
    physics = CourseFactory(center=center_a, name="Física")
    chemistry = CourseFactory(center=center_a, name="Química")
    course_b = CourseFactory(center=center_b, name="Curso B")

    ns = SimpleNamespace(
        center_a=center_a,
        center_b=center_b,
        physics=physics,
        chemistry=chemistry,
        course_b=course_b,
        lab_fis_1=LaboratoryFactory(course=physics, name="Física Experimental"),
        lab_fis_2=LaboratoryFactory(course=physics, name="Óptica"),
        lab_qui=LaboratoryFactory(course=chemistry, name="Química Geral"),
        lab_b=LaboratoryFactory(course=course_b, name="Laboratório B"),
    )

    ns.admin = UserFactory(email="adm@exemplo.com", is_superuser=True, is_staff=True)
    ns.center_director_a = UserFactory(email="dir_centro_a@exemplo.com")
    ns.center_director_b = UserFactory(email="dir_centro_b@exemplo.com")
    ns.course_director_physics = UserFactory(email="dir_fisica@exemplo.com")
    ns.professor_fis_1 = UserFactory(email="prof_fis_1@exemplo.com")
    ns.professor_b = UserFactory(email="prof_b@exemplo.com")
    ns.lab_assistant_fis_1 = UserFactory(email="bolsista_lab_fis_1@exemplo.com")
    ns.course_assistant_physics = UserFactory(email="bolsista_curso_fisica@exemplo.com")
    ns.center_assistant_a = UserFactory(email="bolsista_centro_a@exemplo.com")
    ns.common = UserFactory(email="comum@exemplo.com")

    grant(ns.center_director_a, Role.CENTER_DIRECTOR, center_a)
    grant(ns.center_director_b, Role.CENTER_DIRECTOR, center_b)
    grant(ns.course_director_physics, Role.COURSE_DIRECTOR, physics)
    grant(ns.professor_fis_1, Role.LAB_PROFESSOR, ns.lab_fis_1)
    grant(ns.professor_b, Role.LAB_PROFESSOR, ns.lab_b)
    grant(ns.lab_assistant_fis_1, Role.LAB_ASSISTANT, ns.lab_fis_1)
    grant(ns.course_assistant_physics, Role.COURSE_ASSISTANT, physics)
    grant(ns.center_assistant_a, Role.CENTER_ASSISTANT, center_a)
    return ns
