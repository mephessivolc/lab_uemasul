from datetime import timedelta

import pytest
from django.contrib.auth import authenticate
from django.test import RequestFactory, override_settings
from django.urls import reverse

from apps.accounts.models import LoginAttempt

from .factories import UserFactory

pytestmark = pytest.mark.django_db

PASSWORD = "senha-de-teste-123"


@pytest.fixture
def user():
    return UserFactory(email="maria@exemplo.com", cpf="52998224725", password=PASSWORD)


def request_from(ip="10.0.0.1"):
    return RequestFactory().post("/entrar/", REMOTE_ADDR=ip)


class TestIdentifiers:
    @pytest.mark.parametrize(
        "identifier",
        ["maria@exemplo.com", "MARIA@Exemplo.com", "52998224725", "529.982.247-25"],
    )
    def test_login_with_email_or_cpf(self, user, identifier):
        assert authenticate(request_from(), username=identifier, password=PASSWORD) == user

    def test_wrong_password(self, user):
        assert authenticate(request_from(), username="maria@exemplo.com", password="errada") is None

    @pytest.mark.parametrize("identifier", ["ninguem@exemplo.com", "maria", "12345678900", ""])
    def test_unknown_or_invalid_identifier(self, user, identifier):
        assert authenticate(request_from(), username=identifier, password=PASSWORD) is None

    def test_inactive_user_cannot_login(self, user):
        user.is_active = False
        user.save()
        assert authenticate(request_from(), username="maria@exemplo.com", password=PASSWORD) is None


class TestLockout:
    def fail(self, times, identifier="maria@exemplo.com", ip="10.0.0.1"):
        for _ in range(times):
            authenticate(request_from(ip), username=identifier, password="errada")

    def test_attempts_are_recorded(self, user):
        self.fail(2)
        authenticate(request_from(), username="529.982.247-25", password=PASSWORD)
        assert LoginAttempt.objects.filter(succeeded=False).count() == 2
        # O CPF é registrado normalizado, só com números.
        assert LoginAttempt.objects.filter(identifier="52998224725", succeeded=True).exists()

    def test_five_failures_lock_even_with_correct_password(self, user):
        self.fail(5)
        assert authenticate(request_from(), username="maria@exemplo.com", password=PASSWORD) is None

    def test_lock_expires_after_window(self, user):
        self.fail(5)
        LoginAttempt.objects.update(
            created_at=LoginAttempt.objects.first().created_at - timedelta(minutes=16)
        )
        assert authenticate(request_from(), username="maria@exemplo.com", password=PASSWORD) == user

    def test_success_resets_count(self, user):
        self.fail(4)
        assert authenticate(request_from(), username="maria@exemplo.com", password=PASSWORD) == user
        self.fail(4)
        assert authenticate(request_from(), username="maria@exemplo.com", password=PASSWORD) == user

    @override_settings(LOGIN_MAX_FAILURES_PER_IP=6)
    def test_many_failures_from_same_ip_lock_the_ip(self, user):
        for n in range(6):
            self.fail(1, identifier=f"outra{n}")
        assert authenticate(request_from(), username="maria@exemplo.com", password=PASSWORD) is None
        assert (
            authenticate(request_from("10.0.0.2"), username="maria@exemplo.com", password=PASSWORD)
            == user
        )

    def test_login_form_explains_lock(self, client, user):
        self.fail(5, ip="127.0.0.1")
        response = client.post(
            reverse("accounts:login"), {"username": "maria@exemplo.com", "password": PASSWORD}
        )
        assert response.status_code == 200
        assert "Muitas tentativas" in response.content.decode()

    def test_admin_login_goes_through_system_login(self, client, user):
        """O painel usa a tela de entrada do sistema (bloqueios, políticas e 2 etapas)."""
        response = client.post(
            reverse("admin:login"), {"username": "maria@exemplo.com", "password": PASSWORD}
        )
        assert response.status_code == 302
        assert response.url.startswith(reverse("accounts:login"))
        assert "_auth_user_id" not in client.session
