"""Matriz de permissões (especificação, seção 6) — bloco "Organização".

Cada linha da matriz vira um conjunto de casos: quem pode e quem não pode.
"""

import pytest
from django.utils import timezone

from apps.organization import policies
from apps.organization.models import Role, RoleAssignment
from apps.organization.tests.factories import grant

pytestmark = pytest.mark.django_db

EVERYONE = [
    "admin",
    "center_director_a",
    "center_director_b",
    "course_director_physics",
    "professor_fis_1",
    "professor_b",
    "lab_assistant_fis_1",
    "course_assistant_physics",
    "center_assistant_a",
    "common",
]


def assert_only(org, allowed, check):
    for name in EVERYONE:
        expected = name in allowed
        assert check(getattr(org, name)) is expected, f"{name}: esperado {expected}"


class TestAdmin:
    def test_superuser_is_admin(self, org):
        assert policies.is_system_admin(org.admin)

    def test_admin_assignment_makes_admin(self, org):
        grant(org.common, Role.SYSTEM_ADMIN)
        assert policies.is_system_admin(org.common)

    def test_inactive_user_has_no_permissions(self, org):
        org.admin.is_active = False
        assert not policies.is_system_admin(org.admin)

    def test_only_admin_manages_organization(self, org):
        assert_only(org, {"admin"}, policies.can_manage_organization)


class TestAssignRoles:
    def test_system_admin_role(self, org):
        assert_only(org, {"admin"}, lambda u: policies.can_assign_role(u, Role.SYSTEM_ADMIN))

    def test_center_director_role(self, org):
        assert_only(
            org,
            {"admin"},
            lambda u: policies.can_assign_role(u, Role.CENTER_DIRECTOR, center=org.center_a),
        )

    def test_center_assistant(self, org):
        assert_only(
            org,
            {"admin", "center_director_a"},
            lambda u: policies.can_assign_role(u, Role.CENTER_ASSISTANT, center=org.center_a),
        )

    @pytest.mark.parametrize("role", [Role.COURSE_DIRECTOR, Role.COURSE_ASSISTANT])
    def test_course_roles(self, org, role):
        assert_only(
            org,
            {"admin", "center_director_a"},
            lambda u: policies.can_assign_role(u, role, course=org.physics),
        )

    def test_lab_professor(self, org):
        assert_only(
            org,
            {"admin", "center_director_a"},
            lambda u: policies.can_assign_role(u, Role.LAB_PROFESSOR, laboratory=org.lab_fis_1),
        )

    def test_lab_assistant_in_lab_with_professor(self, org):
        # Só o professor do laboratório (e o ADM): não há substituição.
        assert_only(
            org,
            {"admin", "professor_fis_1"},
            lambda u: policies.can_assign_role(u, Role.LAB_ASSISTANT, laboratory=org.lab_fis_1),
        )

    def test_lab_assistant_in_lab_without_professor(self, org):
        # Óptica não tem professor: o diretor de curso substitui.
        assert_only(
            org,
            {"admin", "course_director_physics"},
            lambda u: policies.can_assign_role(u, Role.LAB_ASSISTANT, laboratory=org.lab_fis_2),
        )

    def test_lab_assistant_without_professor_nor_course_director(self, org):
        # Química: sem professor e sem diretor de curso → diretor de centro.
        assert_only(
            org,
            {"admin", "center_director_a"},
            lambda u: policies.can_assign_role(u, Role.LAB_ASSISTANT, laboratory=org.lab_qui),
        )

    def test_director_of_other_center_has_no_power(self, org):
        assert not policies.can_assign_role(
            org.center_director_b, Role.LAB_PROFESSOR, laboratory=org.lab_fis_1
        )

    def test_can_end_follows_same_rule(self, org):
        assignment = RoleAssignment.objects.get(user=org.lab_assistant_fis_1)
        assert policies.can_end_assignment(org.professor_fis_1, assignment)
        assert not policies.can_end_assignment(org.lab_assistant_fis_1, assignment)
        assert not policies.can_end_assignment(org.professor_b, assignment)


class TestSubstitutionChain:
    def test_professor_acts_on_own_lab_only(self, org):
        assert policies.can_act_as_lab_professor(org.professor_fis_1, org.lab_fis_1)
        assert not policies.can_act_as_lab_professor(org.professor_fis_1, org.lab_fis_2)
        assert not policies.can_act_as_lab_professor(org.professor_b, org.lab_fis_1)

    def test_course_director_only_when_intervention_is_open(self, org):
        assert not policies.can_act_as_lab_professor(org.course_director_physics, org.lab_fis_1)
        assert policies.can_act_as_lab_professor(
            org.course_director_physics, org.lab_fis_1, intervention_open=True
        )

    def test_center_director_only_if_course_has_no_director(self, org):
        # Física tem diretor de curso: o diretor de centro não entra.
        assert not policies.can_act_as_lab_professor(
            org.center_director_a, org.lab_fis_2, intervention_open=True
        )
        # Química não tem diretor de curso nem professor.
        assert policies.can_act_as_lab_professor(org.center_director_a, org.lab_qui)

    def test_center_director_can_be_excluded_from_chain(self, org):
        assert not policies.can_act_as_lab_professor(
            org.center_director_a, org.lab_qui, allow_center_director=False
        )

    def test_inactive_professor_does_not_count(self, org):
        org.professor_fis_1.is_active = False
        org.professor_fis_1.save()
        assert not policies.lab_has_professor(org.lab_fis_1)
        assert policies.can_act_as_lab_professor(org.course_director_physics, org.lab_fis_1)


class TestScopes:
    def test_lab_assistant_is_common_user_in_other_labs(self, org):
        assert policies.can_act_as_lab_assistant(org.lab_assistant_fis_1, org.lab_fis_1)
        assert not policies.can_act_as_lab_assistant(org.lab_assistant_fis_1, org.lab_fis_2)

    def test_professor_has_assistant_permissions_in_own_lab(self, org):
        assert policies.can_act_as_lab_assistant(org.professor_fis_1, org.lab_fis_1)

    def test_space_domain_assistants_do_not_operate_equipment(self, org):
        for user in (org.course_assistant_physics, org.center_assistant_a):
            assert not policies.can_act_as_lab_assistant(user, org.lab_fis_1)

    def test_bookings_domain(self, org):
        assert policies.can_handle_lab_bookings(org.course_assistant_physics, org.lab_fis_1)
        assert not policies.can_handle_lab_bookings(org.course_assistant_physics, org.lab_qui)
        assert policies.can_handle_lab_bookings(org.center_assistant_a, org.lab_qui)
        assert not policies.can_handle_lab_bookings(org.center_assistant_a, org.lab_b)
        assert not policies.can_handle_lab_bookings(org.lab_assistant_fis_1, org.lab_fis_1)

    def test_roles_accumulate(self, org):
        # Diretor de centro que também é professor de um laboratório.
        grant(org.center_director_a, Role.LAB_PROFESSOR, org.lab_fis_2)
        assert policies.can_act_as_lab_professor(org.center_director_a, org.lab_fis_2)
        assert policies.is_center_director(org.center_director_a, org.center_a)

    def test_ended_assignment_removes_permission(self, org):
        assignment = RoleAssignment.objects.get(user=org.lab_assistant_fis_1)
        assignment.ended_at = timezone.now()
        assignment.save()
        assert not policies.can_act_as_lab_assistant(org.lab_assistant_fis_1, org.lab_fis_1)
