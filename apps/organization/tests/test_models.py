import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.tests.factories import UserFactory
from apps.organization.models import Role, RoleAssignment

pytestmark = pytest.mark.django_db


def build(user, role, **scope):
    return RoleAssignment(user=user, role=role, **scope)


class TestScopeMatchesRole:
    @pytest.mark.parametrize(
        ("role", "scope_attr"),
        [
            (Role.CENTER_DIRECTOR, "lab_fis_1"),  # diretor de centro exige centro
            (Role.LAB_PROFESSOR, "physics"),  # professor exige laboratório
            (Role.COURSE_ASSISTANT, "center_a"),  # bolsista de curso exige curso
        ],
    )
    def test_wrong_scope_is_rejected_by_database(self, org, role, scope_attr):
        scope = getattr(org, scope_attr)
        field = scope._meta.model_name  # "center", "course" ou "laboratory"
        with pytest.raises(IntegrityError), transaction.atomic():
            RoleAssignment.objects.create(user=org.common, role=role, **{field: scope})

    def test_admin_role_has_no_scope(self, org):
        with pytest.raises(ValidationError):
            build(org.common, Role.SYSTEM_ADMIN, center=org.center_a).full_clean()
        build(org.common, Role.SYSTEM_ADMIN).full_clean()


class TestUniqueness:
    def test_duplicate_active_assignment_is_rejected(self, org):
        with pytest.raises(ValidationError):
            build(org.professor_fis_1, Role.LAB_PROFESSOR, laboratory=org.lab_fis_1).full_clean()

    def test_duplicate_admin_role_is_rejected(self, org):
        RoleAssignment.objects.create(user=org.common, role=Role.SYSTEM_ADMIN)
        with pytest.raises(IntegrityError), transaction.atomic():
            RoleAssignment.objects.create(user=org.common, role=Role.SYSTEM_ADMIN)

    def test_ended_assignment_allows_new_one(self, org):
        current = RoleAssignment.objects.get(user=org.professor_fis_1, laboratory=org.lab_fis_1)
        current.ended_at = timezone.now()
        current.save()
        build(org.professor_fis_1, Role.LAB_PROFESSOR, laboratory=org.lab_fis_1).full_clean()

    def test_only_one_active_center_director(self, org):
        with pytest.raises(ValidationError):
            build(UserFactory(), Role.CENTER_DIRECTOR, center=org.center_a).full_clean()

    def test_only_one_active_course_director(self, org):
        with pytest.raises(ValidationError):
            build(UserFactory(), Role.COURSE_DIRECTOR, course=org.physics).full_clean()

    def test_many_professors_and_assistants_per_lab(self, org):
        build(UserFactory(), Role.LAB_PROFESSOR, laboratory=org.lab_fis_1).full_clean()
        build(UserFactory(), Role.LAB_ASSISTANT, laboratory=org.lab_fis_1).full_clean()


class TestNoPhysicalDeletion:
    def test_units_and_assignments_cannot_be_deleted(self, org):
        for obj in (
            org.center_a,
            org.physics,
            org.lab_fis_1,
            org.center_a.role_assignments.first(),
        ):
            with pytest.raises(PermissionError):
                obj.delete()

    def test_bulk_delete_is_blocked(self, org):
        with pytest.raises(PermissionError):
            RoleAssignment.objects.all().delete()

    def test_deactivate_keeps_record(self, org):
        org.lab_fis_2.deactivate()
        org.lab_fis_2.refresh_from_db()
        assert not org.lab_fis_2.is_active
