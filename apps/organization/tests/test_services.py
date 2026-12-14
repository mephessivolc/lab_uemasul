import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts.tests.factories import UserFactory
from apps.organization import services
from apps.organization.models import Role, RoleAssignment

pytestmark = pytest.mark.django_db


class TestAssignRole:
    def test_professor_assigns_lab_assistant(self, org):
        new = UserFactory()
        assignment = services.assign_role(
            org.professor_fis_1, new, Role.LAB_ASSISTANT, laboratory=org.lab_fis_1
        )
        assert assignment.assigned_by == org.professor_fis_1
        assert assignment.is_active

    def test_assignment_confirms_pending_registration(self, org):
        new = UserFactory(is_confirmed=False)
        services.assign_role(org.professor_fis_1, new, Role.LAB_ASSISTANT, laboratory=org.lab_fis_1)
        new.refresh_from_db()
        assert new.is_confirmed
        assert new.confirmed_by == org.professor_fis_1

    def test_denied_without_permission(self, org):
        with pytest.raises(PermissionDenied):
            services.assign_role(
                org.lab_assistant_fis_1, UserFactory(), Role.LAB_ASSISTANT, laboratory=org.lab_fis_1
            )
        assert not RoleAssignment.objects.filter(assigned_by=org.lab_assistant_fis_1).exists()

    def test_wrong_scope_is_a_validation_error(self, org):
        with pytest.raises(ValidationError, match="exige apenas"):
            services.assign_role(org.admin, UserFactory(), Role.LAB_PROFESSOR, course=org.physics)

    def test_inactive_user_cannot_receive_role(self, org):
        inactive = UserFactory(is_active=False)
        with pytest.raises(ValidationError, match="inativo"):
            services.assign_role(org.admin, inactive, Role.LAB_ASSISTANT, laboratory=org.lab_fis_1)

    def test_inactive_unit_cannot_receive_role(self, org):
        org.physics.deactivate()
        with pytest.raises(ValidationError, match="inativo"):
            services.assign_role(
                org.admin, UserFactory(), Role.LAB_ASSISTANT, laboratory=org.lab_fis_1
            )

    def test_second_center_director_is_rejected(self, org):
        with pytest.raises(ValidationError):
            services.assign_role(
                org.admin, UserFactory(), Role.CENTER_DIRECTOR, center=org.center_a
            )

    def test_duplicate_role_is_rejected(self, org):
        with pytest.raises(ValidationError):
            services.assign_role(
                org.admin, org.professor_fis_1, Role.LAB_PROFESSOR, laboratory=org.lab_fis_1
            )


class TestEndAssignment:
    def test_end_keeps_history(self, org):
        assignment = RoleAssignment.objects.get(user=org.lab_assistant_fis_1)
        services.end_assignment(org.professor_fis_1, assignment, reason="Fim da bolsa.")
        assignment.refresh_from_db()
        assert assignment.ended_at is not None
        assert assignment.ended_by == org.professor_fis_1
        assert assignment.end_reason == "Fim da bolsa."
        assert RoleAssignment.objects.filter(pk=assignment.pk).exists()

    def test_cannot_end_twice(self, org):
        assignment = RoleAssignment.objects.get(user=org.lab_assistant_fis_1)
        services.end_assignment(org.professor_fis_1, assignment)
        with pytest.raises(ValidationError):
            services.end_assignment(org.professor_fis_1, assignment)

    def test_denied_without_permission(self, org):
        assignment = RoleAssignment.objects.get(user=org.professor_fis_1)
        with pytest.raises(PermissionDenied):
            services.end_assignment(org.professor_fis_1, assignment)

    def test_director_replacement_flow(self, org):
        current = RoleAssignment.objects.get(role=Role.CENTER_DIRECTOR, center=org.center_a)
        services.end_assignment(org.admin, current, reason="Fim do mandato.")
        new = services.assign_role(
            org.admin, UserFactory(), Role.CENTER_DIRECTOR, center=org.center_a
        )
        assert new.is_active
