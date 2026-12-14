from django.db import migrations

REASONS = {
    "LOAN_REJECTION": [
        "Equipamento indisponível no período solicitado.",
        "Quantidade insuficiente no laboratório.",
        "Equipamento em manutenção.",
        "Finalidade incompatível com o uso do equipamento.",
    ],
    "LOAN_ADJUSTMENT": [
        "Quantidade reduzida por disponibilidade do laboratório.",
        "Prazo ajustado ao calendário de uso do laboratório.",
    ],
    "CHANGE_REJECTION": [
        "Dados divergentes do inventário físico.",
        "Cadastro duplicado.",
    ],
    "TRANSFER_DECISION": [
        "Equipamento necessário para as atividades do laboratório de origem.",
        "Quantidade reduzida para manter o mínimo necessário no laboratório de origem.",
    ],
}


def create(apps, schema_editor):
    Reason = apps.get_model("core", "ReasonTemplate")
    for kind, texts in REASONS.items():
        for text in texts:
            Reason.objects.get_or_create(kind=kind, text=text, laboratory=None)


class Migration(migrations.Migration):
    dependencies = [("core", "0001_reason_templates")]

    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
