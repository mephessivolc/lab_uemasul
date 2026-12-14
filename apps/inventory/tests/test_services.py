from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from apps.inventory import services
from apps.inventory.models import (
    ChangeKind,
    Equipment,
    EquipmentChangeRequest,
    MovementKind,
    RequestStatus,
    TransferRequest,
)
from apps.organization.tests.factories import LaboratoryFactory

from .factories import EquipmentFactory, category, stock, unit

pytestmark = pytest.mark.django_db


def data(code="FIS-100", **overrides):
    values = {
        "code": code,
        "name": "Osciloscópio",
        "category": category("DURABLE"),
        "unit": unit("un"),
        "description": "",
        "kit_contents": "",
        "patrimony": "",
        "location": "Armário 3",
        "min_stock": None,
    }
    values.update(overrides)
    return values


def age(obj, hours):
    type(obj).objects.filter(pk=obj.pk).update(created_at=timezone.now() - timedelta(hours=hours))
    obj.refresh_from_db()


class TestCreateAndPending:
    def test_professor_creates_directly_with_initial_entry(self, org):
        eq, pending = services.create_equipment(
            org.professor_fis_1, org.lab_fis_1, data(), initial_quantity=Decimal(4)
        )
        assert not pending
        assert eq.balances()["total"] == 4
        assert eq.movements.get().kind == MovementKind.ENTRY

    def test_assistant_creates_pending_request(self, org):
        change, pending = services.create_equipment(
            org.lab_assistant_fis_1, org.lab_fis_1, data(), initial_quantity=Decimal(2)
        )
        assert pending
        assert change.kind == ChangeKind.CREATE
        assert not Equipment.objects.filter(code="FIS-100").exists()

    def test_approval_applies_the_change(self, org):
        change, _ = services.create_equipment(
            org.lab_assistant_fis_1, org.lab_fis_1, data(), initial_quantity=Decimal(2)
        )
        services.decide_change(org.professor_fis_1, change, approve=True)
        change.refresh_from_db()
        eq = Equipment.objects.get(code="FIS-100")
        assert change.status == RequestStatus.APPROVED and change.equipment == eq
        assert eq.balances()["total"] == 2
        # A movimentação é registrada em nome de quem propôs.
        assert eq.movements.get().created_by == org.lab_assistant_fis_1

    def test_rejection_requires_reason(self, org):
        change, _ = services.create_equipment(org.lab_assistant_fis_1, org.lab_fis_1, data())
        with pytest.raises(ValidationError, match="motivo"):
            services.decide_change(org.professor_fis_1, change, approve=False)
        services.decide_change(org.professor_fis_1, change, approve=False, reason="Duplicado.")
        change.refresh_from_db()
        assert change.status == RequestStatus.REJECTED

    def test_cannot_decide_twice(self, org):
        change, _ = services.create_equipment(org.lab_assistant_fis_1, org.lab_fis_1, data())
        services.decide_change(org.professor_fis_1, change, approve=True)
        with pytest.raises(ValidationError, match="já foi decidido"):
            services.decide_change(org.professor_fis_1, change, approve=True)

    def test_course_director_decides_only_after_72h(self, org):
        change, _ = services.create_equipment(org.lab_assistant_fis_1, org.lab_fis_1, data())
        with pytest.raises(PermissionDenied):
            services.decide_change(org.course_director_physics, change, approve=True)
        age(change, 73)
        services.decide_change(org.course_director_physics, change, approve=True)

    def test_others_cannot_create(self, org):
        for user in (org.common, org.course_assistant_physics, org.professor_b):
            with pytest.raises(PermissionDenied):
                services.create_equipment(user, org.lab_fis_1, data())

    def test_duplicate_code(self, org):
        EquipmentFactory(code="FIS-100", laboratory=org.lab_fis_1)
        with pytest.raises(ValidationError):
            services.create_equipment(org.professor_fis_1, org.lab_fis_1, data(code="fis-100"))

    def test_pending_update_shows_only_differences(self, org):
        eq = EquipmentFactory(laboratory=org.lab_fis_1, code="FIS-100", name="Osciloscópio")
        change, pending = services.update_equipment(
            org.lab_assistant_fis_1, eq, data(name="Osciloscópio digital", location="Armário 1")
        )
        assert pending
        assert services.describe_change(change) == [("Nome", "Osciloscópio → Osciloscópio digital")]
        services.decide_change(org.professor_fis_1, change, approve=True)
        eq.refresh_from_db()
        assert eq.name == "Osciloscópio digital"


class TestStockChanges:
    def test_assistant_stock_change_is_pending(self, org):
        eq = EquipmentFactory(laboratory=org.lab_fis_1)
        change, pending = services.change_stock(
            org.lab_assistant_fis_1, eq, MovementKind.ENTRY, "3", note="Compra"
        )
        assert pending and eq.balances()["total"] == 0
        services.decide_change(org.professor_fis_1, change, approve=True)
        assert eq.balances()["total"] == 3

    def test_professor_repair_is_direct(self, org):
        eq = EquipmentFactory(laboratory=org.lab_fis_1)
        stock(eq, 3, org.admin)
        stock(eq, 2, org.admin, MovementKind.DAMAGE)
        services.change_stock(org.professor_fis_1, eq, MovementKind.REPAIR, 1)
        assert eq.balances()["damaged"] == 1

    def test_only_manual_kinds(self, org):
        eq = EquipmentFactory(laboratory=org.lab_fis_1)
        with pytest.raises(ValidationError):
            services.change_stock(org.professor_fis_1, eq, MovementKind.CHECKOUT, 1)

    def test_write_off_only_professor(self, org):
        eq = EquipmentFactory(laboratory=org.lab_fis_1)
        stock(eq, 2, org.admin)
        stock(eq, 1, org.admin, MovementKind.DAMAGE)
        with pytest.raises(PermissionDenied):
            services.write_off(org.lab_assistant_fis_1, eq, 1, note="quebrou")
        services.write_off(org.professor_fis_1, eq, 1, note="quebrou")
        assert eq.balances()["total"] == 1

    def test_deactivate_blocked_with_committed_stock(self, org):
        eq = EquipmentFactory(laboratory=org.lab_fis_1)
        stock(eq, 2, org.admin)
        stock(eq, 1, org.admin, MovementKind.COMMIT)
        with pytest.raises(ValidationError, match="comprometidas"):
            services.deactivate_equipment(org.professor_fis_1, eq)
        stock(eq, 1, org.admin, MovementKind.RELEASE)
        services.deactivate_equipment(org.professor_fis_1, eq)
        eq.refresh_from_db()
        assert not eq.is_active


class TestTransfers:
    @pytest.fixture
    def setup(self, org):
        from apps.organization.models import Role
        from apps.organization.tests.factories import grant

        source = EquipmentFactory(laboratory=org.lab_fis_1, code="FIS-1")
        stock(source, 10, org.admin)
        grant(
            org.professor_b, Role.LAB_PROFESSOR, org.lab_qui
        )  # professor de Química (mesmo centro)
        return source

    def test_full_flow_creates_equipment_in_destination(self, org, setup):
        transfer = services.request_transfer(
            org.professor_b, setup, org.lab_qui, "4", justification="Aulas práticas"
        )
        services.decide_transfer(org.professor_fis_1, transfer, approve=True)
        transfer.refresh_from_db()
        target = transfer.target_equipment
        assert target.laboratory == org.lab_qui
        assert setup.balances()["total"] == 6
        assert target.balances()["total"] == 4
        assert transfer.status == RequestStatus.APPROVED

    def test_into_existing_equipment(self, org, setup):
        existing = EquipmentFactory(laboratory=org.lab_qui)
        transfer = services.request_transfer(
            org.professor_b, setup, org.lab_qui, 2, justification="x", target=existing
        )
        services.decide_transfer(org.professor_fis_1, transfer, approve=True)
        assert existing.balances()["total"] == 2

    def test_partial_approval_requires_reason(self, org, setup):
        transfer = services.request_transfer(
            org.professor_b, setup, org.lab_qui, 4, justification="x"
        )
        with pytest.raises(ValidationError, match="parcial"):
            services.decide_transfer(
                org.professor_fis_1, transfer, approve=True, approved_quantity=2
            )
        services.decide_transfer(
            org.professor_fis_1, transfer, approve=True, approved_quantity=2, reason="Só 2 sobram."
        )
        assert setup.balances()["total"] == 8

    def test_only_destination_professor_requests(self, org, setup):
        for user in (org.lab_assistant_fis_1, org.common, org.course_director_physics):
            with pytest.raises(PermissionDenied):
                services.request_transfer(user, setup, org.lab_qui, 1, justification="x")

    def test_other_center_is_rejected(self, org, setup):
        with pytest.raises(ValidationError, match="mesmo centro"):
            services.request_transfer(org.professor_b, setup, org.lab_b, 1, justification="x")

    def test_quantity_limited_to_available(self, org, setup):
        with pytest.raises(ValidationError, match="disponível"):
            services.request_transfer(org.professor_b, setup, org.lab_qui, 11, justification="x")

    def test_center_director_never_decides(self, org):
        lab_without_prof = LaboratoryFactory(course=org.chemistry)  # Química: sem diretor de curso
        source = EquipmentFactory(laboratory=lab_without_prof)
        stock(source, 3, org.admin)
        from apps.organization.models import Role
        from apps.organization.tests.factories import grant

        grant(org.professor_b, Role.LAB_PROFESSOR, org.lab_qui)
        transfer = services.request_transfer(
            org.professor_b, source, org.lab_qui, 1, justification="x"
        )
        age(transfer, 100)
        with pytest.raises(PermissionDenied):
            services.decide_transfer(org.center_director_a, transfer, approve=True)

    def test_course_director_decides_after_72h(self, org, setup):
        transfer = services.request_transfer(
            org.professor_b, setup, org.lab_qui, 1, justification="x"
        )
        with pytest.raises(PermissionDenied):
            services.decide_transfer(org.course_director_physics, transfer, approve=True)
        age(transfer, 73)
        services.decide_transfer(org.course_director_physics, transfer, approve=True)
        assert TransferRequest.objects.get(pk=transfer.pk).status == RequestStatus.APPROVED


def test_pending_requests_are_never_deleted(org):
    change, _ = services.create_equipment(org.lab_assistant_fis_1, org.lab_fis_1, data())
    with pytest.raises(PermissionError):
        change.delete()
    with pytest.raises(PermissionError):
        EquipmentChangeRequest.objects.all().delete()
