from django.conf import settings
from django.core import mail


def test_locale_and_timezone():
    assert settings.LANGUAGE_CODE == "pt-br"
    assert settings.TIME_ZONE == "America/Fortaleza"
    assert settings.USE_TZ


def test_custom_user_model():
    assert settings.AUTH_USER_MODEL == "accounts.User"


def test_database_is_postgresql():
    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"


def test_private_storage_has_no_public_url():
    from config.settings import base

    assert base.STORAGES["private"]["OPTIONS"]["base_url"] is None


def test_email_goes_to_outbox_with_default_sender():
    mail.send_mail("Teste", "Corpo", None, ["pessoa@exemplo.com"])
    assert len(mail.outbox) == 1
    assert mail.outbox[0].from_email == settings.DEFAULT_FROM_EMAIL
