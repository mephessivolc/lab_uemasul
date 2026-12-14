import pytest
from django.urls import reverse

from apps.accounts.tests.factories import UserFactory
from apps.organization.models import Role, RoleAssignment

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client_org(client, org):
    client.force_login(org.admin)
    return client


@pytest.mark.parametrize("model", ["center", "course", "laboratory", "roleassignment"])
def test_admin_pages_load(admin_client_org, model):
    assert (
        admin_client_org.get(reverse(f"admin:organization_{model}_changelist")).status_code == 200
    )
    assert admin_client_org.get(reverse(f"admin:organization_{model}_add")).status_code == 200


def test_admin_creates_assignment_through_service(admin_client_org, org):
    new = UserFactory(is_confirmed=False)
    response = admin_client_org.post(
        reverse("admin:organization_roleassignment_add"),
        {"user": new.pk, "role": Role.LAB_ASSISTANT, "laboratory": org.lab_fis_2.pk},
    )
    assert response.status_code == 302
    assignment = RoleAssignment.objects.get(user=new)
    assert assignment.assigned_by == org.admin
    new.refresh_from_db()
    assert new.is_confirmed


def test_admin_cannot_delete(admin_client_org, org):
    url = reverse("admin:organization_laboratory_delete", args=[org.lab_fis_1.pk])
    assert admin_client_org.get(url).status_code == 403


def test_admin_action_ends_assignment(admin_client_org, org):
    assignment = RoleAssignment.objects.get(user=org.lab_assistant_fis_1)
    admin_client_org.post(
        reverse("admin:organization_roleassignment_changelist"),
        {"action": "end_selected", "_selected_action": [assignment.pk]},
    )
    assignment.refresh_from_db()
    assert assignment.ended_by == org.admin


def test_admin_shows_scope_error_in_form(admin_client_org, org):
    response = admin_client_org.post(
        reverse("admin:organization_roleassignment_add"),
        {"user": org.common.pk, "role": Role.LAB_PROFESSOR, "course": org.physics.pk},
    )
    assert response.status_code == 200
    assert "exige apenas" in response.content.decode()
    assert not RoleAssignment.objects.filter(user=org.common).exists()
