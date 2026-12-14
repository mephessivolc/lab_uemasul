import pytest
from django.urls import reverse

from apps.audit.context import acting_as
from apps.audit.models import AuditAction, AuditLog
from apps.inventory.tests.factories import EquipmentFactory
from apps.organization import services as org_services
from apps.organization.models import Role

pytestmark = pytest.mark.django_db


def logs_for(obj):
    return AuditLog.objects.filter(object_id=str(obj.pk), content_type__model=obj._meta.model_name)


def test_creation_and_update_with_actor_and_diff(org):
    with acting_as(org.professor_fis_1):
        eq = EquipmentFactory(laboratory=org.lab_fis_1, name="Osciloscópio")
        eq.name = "Osciloscópio digital"
        eq.save()
    created, updated = logs_for(eq).order_by("pk")
    assert created.action == AuditAction.CREATE and created.actor == org.professor_fis_1
    assert updated.changes == {"name": ["Osciloscópio", "Osciloscópio digital"]}
    assert (updated.laboratory, updated.course, updated.center) == (
        org.lab_fis_1,
        org.physics,
        org.center_a,
    )


def test_unchanged_save_is_not_logged(org):
    eq = EquipmentFactory(laboratory=org.lab_fis_1)
    before = logs_for(eq).count()
    eq.save()
    assert logs_for(eq).count() == before


def test_password_is_never_logged(org):
    org.common.set_password("outra-senha-123")
    org.common.save()
    assert all("password" not in log.changes for log in logs_for(org.common))


def test_role_assignment_scope_and_automatic_actor(org):
    from apps.accounts.tests.factories import UserFactory

    assignment = org_services.assign_role(
        org.professor_fis_1, UserFactory(), Role.LAB_ASSISTANT, laboratory=org.lab_fis_1
    )
    log = logs_for(assignment).get()
    assert log.actor is None  # fora de uma requisição e sem acting_as: "sistema"
    assert log.laboratory == org.lab_fis_1


def test_logs_are_immutable(org):
    log = AuditLog.objects.first()
    with pytest.raises(PermissionError):
        log.save()
    with pytest.raises(PermissionError):
        log.delete()
    with pytest.raises(PermissionError):
        AuditLog.objects.all().delete()


def test_request_user_is_recorded_through_middleware(client, org):
    from apps.inventory.tests.factories import category, unit

    client.force_login(org.professor_fis_1)
    client.post(
        reverse("inventory:create"),
        {
            "laboratory": org.lab_fis_1.pk,
            "code": "AUD-1",
            "name": "Balança",
            "category": category().pk,
            "unit": unit().pk,
        },
    )
    log = AuditLog.objects.get(object_repr__contains="AUD-1")
    assert log.actor == org.professor_fis_1


class TestAuditView:
    def test_scope_per_role(self, client, org):
        EquipmentFactory(laboratory=org.lab_fis_1, name="Da Física")
        EquipmentFactory(laboratory=org.lab_b, name="Do centro B")

        client.force_login(org.professor_fis_1)
        content = client.get(reverse("audit:list")).content.decode()
        assert "Da Física" in content and "Do centro B" not in content

        client.force_login(org.center_director_b)
        content = client.get(reverse("audit:list")).content.decode()
        assert "Do centro B" in content and "Da Física" not in content

        client.force_login(org.admin)
        content = client.get(reverse("audit:list")).content.decode()
        assert "Da Física" in content and "Do centro B" in content

    @pytest.mark.parametrize("name", ["common", "lab_assistant_fis_1", "course_assistant_physics"])
    def test_forbidden_without_role(self, client, org, name):
        client.force_login(getattr(org, name))
        assert client.get(reverse("audit:list")).status_code == 403

    def test_filters(self, client, org):
        EquipmentFactory(laboratory=org.lab_fis_1, name="Filtrável")
        client.force_login(org.admin)
        response = client.get(reverse("audit:list"), {"q": "Filtrável", "de": "2000-01-01"})
        assert "Filtrável" in response.content.decode()


def test_reason_picker_in_reject_form(client, org):
    from apps.loans.tests.helpers import equipment, request

    loan = request(org.common, (equipment(org), 1)).lab_loans.get()
    client.force_login(org.lab_assistant_fis_1)
    content = client.get(reverse("loans:detail", args=[loan.pk])).content.decode()
    assert "Equipamento em manutenção." in content
    assert 'data-fill-target="reject-reason"' in content


@pytest.mark.parametrize(
    "url_name",
    [
        "admin:audit_auditlog_changelist",
        "admin:notifications_outboundmessage_changelist",
        "admin:notifications_reminderlog_changelist",
        "admin:core_reasontemplate_changelist",
    ],
)
def test_admin_pages(client, org, url_name):
    client.force_login(org.admin)
    assert client.get(reverse(url_name)).status_code == 200


def test_reason_picker_targets_each_pending_change(client, org):
    from apps.inventory import services as inventory_services
    from apps.inventory.models import MovementKind

    eq = EquipmentFactory(laboratory=org.lab_fis_1)
    change, _ = inventory_services.change_stock(
        org.lab_assistant_fis_1, eq, MovementKind.ENTRY, 1, note="x"
    )
    client.force_login(org.professor_fis_1)
    content = client.get(reverse("inventory:pending_changes")).content.decode()
    assert f'data-fill-target="reason-change-{change.pk}"' in content
    assert f'id="reason-change-{change.pk}"' in content
