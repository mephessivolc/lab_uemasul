import unicodedata

import django.contrib.postgres.indexes
from django.contrib.postgres.operations import TrigramExtension
from django.db import migrations, models


def _normalize(text):
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(without_accents.lower().split())


def fill_search_text(apps, schema_editor):
    Equipment = apps.get_model("inventory", "Equipment")
    for pk, code, name in Equipment.objects.values_list("pk", "code", "name"):
        Equipment.objects.filter(pk=pk).update(search_text=_normalize(f"{code} {name}"))


class Migration(migrations.Migration):
    dependencies = [("inventory", "0002_default_units_and_categories")]

    operations = [
        # Exige permissão para criar extensões no banco (veja docs/desempenho-e-seguranca.md).
        TrigramExtension(),
        migrations.AddField(
            model_name="equipment",
            name="search_text",
            field=models.TextField(
                blank=True, default="", editable=False, verbose_name="texto de busca"
            ),
        ),
        migrations.RunPython(fill_search_text, migrations.RunPython.noop),
        migrations.AddIndex(
            model_name="equipment",
            index=django.contrib.postgres.indexes.GinIndex(
                fields=["search_text"], name="inventory_eq_search_trgm", opclasses=["gin_trgm_ops"]
            ),
        ),
        migrations.AddIndex(
            model_name="stockmovement",
            index=models.Index(fields=["equipment", "-created_at"], name="inventory_mov_eq_date_idx"),
        ),
    ]
