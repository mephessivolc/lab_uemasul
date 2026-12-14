from decimal import Decimal

import factory

from apps.inventory.models import Equipment, EquipmentCategory, MovementKind, UnitOfMeasure
from apps.organization.tests.factories import LaboratoryFactory


def category(behavior="DURABLE"):
    return EquipmentCategory.objects.get(behavior=behavior)


def unit(symbol="un"):
    return UnitOfMeasure.objects.get(symbol=symbol)


class EquipmentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Equipment

    laboratory = factory.SubFactory(LaboratoryFactory)
    code = factory.Sequence(lambda n: f"EQ-{n:04d}")
    name = factory.Sequence(lambda n: f"Equipamento {n}")
    category = factory.LazyFunction(category)
    unit = factory.LazyFunction(unit)
    location = "Armário 1"


def stock(equipment, quantity, actor, kind=MovementKind.ENTRY, note="teste"):
    from apps.inventory.services import record_movement

    return record_movement(actor, equipment, kind, Decimal(str(quantity)), note=note)
