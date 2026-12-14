import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_home_renders_base_layout(client):
    response = client.get(reverse("core:home"))
    assert response.status_code == 200
    content = response.content.decode()
    assert "Laboratórios UEMASUL" in content
    assert "bootstrap" in content
    assert 'lang="pt-br"' in content


def test_health_check_reports_database(client):
    response = client.get(reverse("core:health_check"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_404_page_in_portuguese(client):
    response = client.get("/pagina-que-nao-existe/")
    assert response.status_code == 404
    assert "Página não encontrada" in response.content.decode()
