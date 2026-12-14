from django.db import migrations, models


class Migration(migrations.Migration):
    """O e-mail passa a identificar o cadastro; o username deixa de existir.

    Entra o apelido, opcional, usado apenas para exibição interna.
    """

    dependencies = [("accounts", "0004_default_login_policies")]

    operations = [
        migrations.RemoveField(model_name="user", name="username"),
        migrations.AddField(
            model_name="user",
            name="nickname",
            field=models.CharField(
                blank=True,
                help_text="Como prefere ser chamado no sistema (opcional). Vazio = primeiro nome.",
                max_length=60,
                verbose_name="apelido",
            ),
        ),
    ]
