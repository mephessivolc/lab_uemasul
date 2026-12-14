from django.db import migrations

UNITS = [
    ("Unidade", "un", "COUNT", 0),
    ("Par", "par", "COUNT", 0),
    ("Caixa", "cx", "COUNT", 0),
    ("Pacote", "pct", "COUNT", 0),
    ("Litro", "L", "VOLUME", 3),
    ("Mililitro", "mL", "VOLUME", 0),
    ("Quilograma", "kg", "MASS", 3),
    ("Grama", "g", "MASS", 2),
    ("Metro", "m", "LENGTH", 2),
    ("Centímetro", "cm", "LENGTH", 0),
]

CATEGORIES = [
    ("Durável", "DURABLE"),
    ("Kit", "KIT"),
    ("Consumível", "CONSUMABLE"),
]


def create_defaults(apps, schema_editor):
    Unit = apps.get_model("inventory", "UnitOfMeasure")
    Category = apps.get_model("inventory", "EquipmentCategory")
    for name, symbol, dimension, decimals in UNITS:
        Unit.objects.get_or_create(
            symbol=symbol,
            defaults={"name": name, "dimension": dimension, "decimal_places": decimals},
        )
    for name, behavior in CATEGORIES:
        Category.objects.get_or_create(name=name, defaults={"behavior": behavior})


class Migration(migrations.Migration):
    dependencies = [("inventory", "0001_initial")]

    operations = [migrations.RunPython(create_defaults, migrations.RunPython.noop)]
