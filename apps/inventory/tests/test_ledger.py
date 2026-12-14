from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.inventory.models import MovementKind as K
from apps.inventory.models import StockMovement
from apps.inventory.services import record_movement

from .factories import EquipmentFactory, category, stock, unit

pytestmark = pytest.mark.django_db
D = Decimal


def test_balances_follow_the_ledger(org):
    eq = EquipmentFactory(laboratory=org.lab_fis_1)
    actor = org.professor_fis_1
    for kind, quantity in [
        (K.ENTRY, 10),
        (K.COMMIT, 4),
        (K.CHECKOUT, 3),
        (K.RELEASE, 1),
        (K.RETURN, 2),
        (K.DAMAGE, 1),
    ]:
        stock(eq, quantity, actor, kind)
    b = eq.balances()
    assert (b["total"], b["committed"], b["loaned"], b["damaged"]) == (D(10), D(0), D(1), D(1))
    assert b["available"] == D(8)

    stock(eq, 1, actor, K.WRITE_OFF, note="quebrado")
    b = eq.balances()
    assert (b["total"], b["damaged"], b["available"]) == (D(9), D(0), D(8))


@pytest.mark.parametrize(
    ("kind", "quantity", "message"),
    [
        (K.ADJUSTMENT_DECREASE, 6, "total ficaria negativo"),
        (K.COMMIT, 6, "disponível ficaria negativo"),
        (K.REPAIR, 1, "danificada ficaria negativo"),
        (K.WRITE_OFF, 1, "danificada ficaria negativo"),
        (K.CHECKOUT, 1, "comprometida ficaria negativo"),
    ],
)
def test_balances_never_go_negative(org, kind, quantity, message):
    eq = EquipmentFactory(laboratory=org.lab_fis_1)
    stock(eq, 5, org.admin)
    with pytest.raises(ValidationError, match=message):
        record_movement(org.admin, eq, kind, quantity, note="x")


def test_movements_are_immutable(org):
    eq = EquipmentFactory(laboratory=org.lab_fis_1)
    movement = stock(eq, 5, org.admin)
    with pytest.raises(PermissionError):
        movement.save()
    with pytest.raises(PermissionError):
        movement.delete()
    with pytest.raises(PermissionError):
        StockMovement.objects.all().delete()


def test_adjustments_require_a_note(org):
    eq = EquipmentFactory(laboratory=org.lab_fis_1)
    stock(eq, 5, org.admin)
    with pytest.raises(ValidationError, match="motivo"):
        record_movement(org.admin, eq, K.ADJUSTMENT_DECREASE, 1)


class TestUnits:
    def test_consumable_accepts_decimals_of_its_unit(self, org):
        eq = EquipmentFactory(
            laboratory=org.lab_qui, category=category("CONSUMABLE"), unit=unit("L")
        )
        stock(eq, "2.5", org.admin)
        stock(eq, "0.25", org.admin, K.COMMIT)
        assert eq.balances()["available"] == D("2.25")

    def test_integer_unit_rejects_fraction(self, org):
        eq = EquipmentFactory(laboratory=org.lab_fis_1)
        with pytest.raises(ValidationError, match="números inteiros"):
            stock(eq, "1.5", org.admin)

    def test_durable_cannot_use_decimal_unit(self, org):
        eq = EquipmentFactory.build(laboratory=org.lab_fis_1, unit=unit("L"))
        with pytest.raises(ValidationError, match="unidades inteiras"):
            eq.full_clean()

    def test_unit_is_locked_after_movements(self, org):
        eq = EquipmentFactory(laboratory=org.lab_fis_1)
        stock(eq, 1, org.admin)
        eq.unit = unit("par")
        with pytest.raises(ValidationError, match="não pode ser alterada"):
            eq.full_clean()

    def test_kit_movements_only_for_kits(self, org):
        eq = EquipmentFactory(laboratory=org.lab_fis_1)
        stock(eq, 2, org.admin)
        with pytest.raises(ValidationError, match="só se aplica a kits"):
            record_movement(org.admin, eq, K.KIT_INCOMPLETE, 1)
        kit = EquipmentFactory(laboratory=org.lab_fis_1, category=category("KIT"))
        stock(kit, 2, org.admin)
        stock(kit, 1, org.admin, K.KIT_INCOMPLETE)
        assert kit.balances()["incomplete"] == 1
        assert kit.balances()["available"] == 2  # kit incompleto continua emprestável


def test_default_units_and_categories_exist():
    assert unit("mL").decimal_places == 0
    assert unit("L").decimal_places == 3
    assert {category(b).name for b in ("DURABLE", "KIT", "CONSUMABLE")} == {
        "Durável",
        "Kit",
        "Consumível",
    }
