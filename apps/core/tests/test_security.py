"""Medidas de segurança da etapa de segurança e desempenho."""

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


class TestHeaders:
    def test_content_security_policy(self, client):
        policy = client.get(reverse("core:home"))["Content-Security-Policy"]
        assert "script-src 'self'" in policy
        assert "object-src 'none'" in policy
        assert "frame-ancestors 'none'" in policy

    def test_extra_headers(self, client):
        response = client.get(reverse("core:home"))
        assert "camera=()" in response["Permissions-Policy"]
        assert response["Cross-Origin-Resource-Policy"] == "same-origin"

    def test_assets_are_local_and_there_is_no_inline_javascript(self, client, org):
        client.force_login(org.professor_fis_1)
        for name in ("core:home", "inventory:list", "loans:my_loans", "loans:lab_queue"):
            content = client.get(reverse(name)).content.decode()
            assert "cdn.jsdelivr" not in content
            assert "vendor/bootstrap-5.3.0/bootstrap.min.css" in content
            assert "js/app.js" in content
            for handler in ("onclick=", "onchange=", "onsubmit="):
                assert handler not in content, f"{handler} em {name}"


class TestRateLimit:
    @override_settings(RATE_LIMIT_ENABLED=True, RATE_LIMIT_PER_MINUTE=3)
    def test_general_limit_returns_429_page(self, client):
        for _ in range(3):
            assert client.get(reverse("core:home")).status_code == 200
        response = client.get(reverse("core:home"))
        assert response.status_code == 429
        assert "Aguarde" in response.content.decode()
        assert response["Retry-After"] == "60"

    @override_settings(RATE_LIMIT_ENABLED=True, RATE_LIMIT_PER_MINUTE=2)
    def test_health_check_is_exempt(self, client):
        for _ in range(5):
            assert client.get(reverse("core:health_check")).status_code == 200

    @override_settings(RATE_LIMIT_ENABLED=True, RATE_LIMIT_PER_MINUTE=2)
    def test_limit_is_per_user(self, client, org):
        client.force_login(org.common)
        client.get(reverse("core:home"))
        client.get(reverse("core:home"))
        assert client.get(reverse("core:home")).status_code == 429
        client.force_login(org.professor_fis_1)
        assert client.get(reverse("core:home")).status_code == 200

    @override_settings(RATE_LIMIT_ENABLED=True)
    def test_signup_has_its_own_stricter_limit(self, client):
        for _ in range(5):
            client.post(reverse("accounts:signup"), {"full_name": "x"})
        response = client.post(reverse("accounts:signup"), {"full_name": "x"})
        assert response.status_code == 429
        # Só os envios contam: a página continua abrindo.
        assert client.get(reverse("accounts:signup")).status_code == 200

    def test_disabled_in_tests_by_default(self, client):
        for _ in range(130):
            client.get(reverse("core:health_check"))
        assert client.get(reverse("core:home")).status_code == 200


class TestUploads:
    def test_photo_too_large_is_refused(self, client, org, settings):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.inventory.tests.factories import category, unit

        settings.UPLOAD_IMAGE_MAX_MB = 0  # qualquer foto passa do limite
        image = _png()
        client.force_login(org.professor_fis_1)
        response = client.post(
            reverse("inventory:create"),
            {
                "laboratory": org.lab_fis_1.pk, "code": "UP-1", "name": "Teste",
                "category": category().pk, "unit": unit().pk,
                "photo": SimpleUploadedFile("foto.png", image, content_type="image/png"),
            },
        )
        assert response.status_code == 200
        assert "A foto passa de" in response.content.decode()

    def test_photo_extension_is_checked(self, client, org):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.inventory.tests.factories import category, unit

        client.force_login(org.professor_fis_1)
        response = client.post(
            reverse("inventory:create"),
            {
                "laboratory": org.lab_fis_1.pk, "code": "UP-2", "name": "Teste",
                "category": category().pk, "unit": unit().pk,
                "photo": SimpleUploadedFile("foto.gif", _gif(), content_type="image/gif"),
            },
        )
        assert "Formato não aceito" in response.content.decode()

    def test_import_size_limit(self, settings):
        from django.core.exceptions import ValidationError
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.inventory import importing

        settings.IMPORT_MAX_MB = 0
        file = SimpleUploadedFile("inv.csv", b"codigo;nome;categoria;unidade;quantidade\n")
        with pytest.raises(ValidationError, match="passa de"):
            importing.read_rows(file)

    def test_import_refuses_zip_bomb(self, settings):
        import io
        import zipfile

        from django.core.exceptions import ValidationError
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.inventory import importing

        settings.IMPORT_MAX_UNCOMPRESSED_MB = 1
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("xl/worksheets/sheet1.xml", b"0" * (2 * 1024 * 1024))
        with pytest.raises(ValidationError, match="grande demais"):
            importing.read_rows(SimpleUploadedFile("bomba.xlsx", buffer.getvalue()))


def _png():
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (5, 5), "red").save(buffer, "PNG")
    return buffer.getvalue()


def _gif():
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (5, 5), "red").save(buffer, "GIF")
    return buffer.getvalue()
