from django.db import migrations

ROLES = [
    "SYSTEM_ADMIN",
    "CENTER_DIRECTOR",
    "COURSE_DIRECTOR",
    "LAB_PROFESSOR",
    "LAB_ASSISTANT",
    "CENTER_ASSISTANT",
    "COURSE_ASSISTANT",
]


def create_policies(apps, schema_editor):
    LoginPolicy = apps.get_model("accounts", "LoginPolicy")
    for role in ROLES:
        LoginPolicy.objects.get_or_create(role=role)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0003_two_factor_login_policy")]

    operations = [migrations.RunPython(create_policies, migrations.RunPython.noop)]
