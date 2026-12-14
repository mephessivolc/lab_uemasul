import time
from datetime import timedelta

import pyotp
import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.accounts import two_factor
from apps.accounts.models import LoginPolicy, TwoFactorDevice
from apps.organization.models import Role

from .factories import UserFactory

pytestmark = pytest.mark.django_db
PASSWORD = "senha-de-teste-123"


def current_code(device, offset_steps=0):
    totp = pyotp.TOTP(device.secret)
    return totp.generate_otp(int(time.time()) // totp.interval + offset_steps)


def enable(user):
    device = two_factor.start_setup(user)
    codes = two_factor.confirm_setup(user, current_code(device))
    device.refresh_from_db()
    return device, codes


def require_for(role, *, two_factor_=False, google=False):
    LoginPolicy.objects.filter(role=role).update(
        require_two_factor=two_factor_, require_google=google
    )


class TestService:
    def test_setup_and_confirm(self):
        user = UserFactory()
        device, codes = enable(user)
        assert device.is_active
        assert len(codes) == 10
        assert two_factor.is_enabled(user)

    def test_wrong_code_does_not_confirm(self):
        user = UserFactory()
        two_factor.start_setup(user)
        with pytest.raises(ValidationError):
            two_factor.confirm_setup(user, "000000")
        assert not two_factor.is_enabled(user)

    def test_same_code_cannot_be_reused(self):
        user = UserFactory()
        device, _ = enable(user)
        code = current_code(device, offset_steps=1)
        assert two_factor.verify(user, code)
        assert not two_factor.verify(user, code)

    def test_recovery_code_is_single_use(self):
        user = UserFactory()
        _, codes = enable(user)
        assert two_factor.verify(user, codes[0].lower())  # sem diferenciar maiúsculas
        assert not two_factor.verify(user, codes[0])
        assert two_factor.unused_recovery_codes(user) == 9

    def test_regenerating_revokes_old_codes(self):
        user = UserFactory()
        _, old = enable(user)
        new = two_factor.regenerate_recovery_codes(user)
        assert not two_factor.verify(user, old[1])
        assert two_factor.verify(user, new[1])

    def test_disable_keeps_history(self):
        user = UserFactory()
        device, codes = enable(user)
        two_factor.disable(user)
        assert not two_factor.is_enabled(user)
        assert TwoFactorDevice.objects.filter(pk=device.pk, disabled_at__isnull=False).exists()
        assert not two_factor.verify(user, codes[0])
        enable(user)  # pode ativar de novo
        assert TwoFactorDevice.objects.filter(user=user).count() == 2

    def test_cannot_disable_when_required(self, org):
        require_for(Role.LAB_PROFESSOR, two_factor_=True)
        enable(org.professor_fis_1)
        with pytest.raises(PermissionDenied):
            two_factor.disable(org.professor_fis_1)

    def test_qr_code_is_svg(self):
        device = two_factor.start_setup(UserFactory())
        assert two_factor.qr_code_svg(device).lstrip().startswith("<?xml")


class TestLoginFlow:
    def login(self, client, user, **extra):
        return client.post(
            reverse("accounts:login"), {"username": user.email, "password": PASSWORD, **extra}
        )

    def test_user_without_two_factor_logs_in_directly(self, client):
        user = UserFactory(password=PASSWORD)
        assert self.login(client, user).url == reverse("core:home")
        assert "_auth_user_id" in client.session

    def test_password_alone_is_not_enough(self, client):
        user = UserFactory(password=PASSWORD)
        device, _ = enable(user)
        response = self.login(client, user)
        assert response.url == reverse("accounts:two_factor_verify")
        assert "_auth_user_id" not in client.session

        response = client.post(
            reverse("accounts:two_factor_verify"), {"code": current_code(device, 1)}
        )
        assert response.url == reverse("core:home")
        assert int(client.session["_auth_user_id"]) == user.pk

    def test_next_is_preserved(self, client):
        user = UserFactory(password=PASSWORD)
        device, _ = enable(user)
        client.post(
            reverse("accounts:login") + "?next=/perfil/",
            {"username": user.email, "password": PASSWORD, "next": "/perfil/"},
        )
        response = client.post(
            reverse("accounts:two_factor_verify"), {"code": current_code(device, 1)}
        )
        assert response.url == "/perfil/"

    def test_too_many_wrong_codes_restart_login(self, client, settings):
        settings.TWO_FACTOR_MAX_FAILURES = 3
        user = UserFactory(password=PASSWORD)
        enable(user)
        self.login(client, user)
        for _ in range(2):
            response = client.post(reverse("accounts:two_factor_verify"), {"code": "123456"})
            assert response.status_code == 200
        response = client.post(reverse("accounts:two_factor_verify"), {"code": "123456"})
        assert response.url == reverse("accounts:login")
        assert client.get(reverse("accounts:two_factor_verify")).url == reverse("accounts:login")

    def test_pending_login_expires(self, client, settings):
        user = UserFactory(password=PASSWORD)
        device, _ = enable(user)
        self.login(client, user)
        session = client.session
        session["pending_login"]["created"] -= timedelta(minutes=11).total_seconds()
        session.save()
        response = client.post(
            reverse("accounts:two_factor_verify"), {"code": current_code(device, 1)}
        )
        assert response.url == reverse("accounts:login")
        assert "_auth_user_id" not in client.session

    def test_mandatory_setup_for_role(self, client, org):
        require_for(Role.LAB_PROFESSOR, two_factor_=True)
        professor = org.professor_fis_1
        professor.set_password(PASSWORD)
        professor.save()
        response = self.login(client, professor)
        assert response.url == reverse("accounts:two_factor_login_setup")
        assert "_auth_user_id" not in client.session

        client.get(reverse("accounts:two_factor_login_setup"))
        device = two_factor.current_device(professor)
        response = client.post(
            reverse("accounts:two_factor_login_setup"), {"code": current_code(device)}
        )
        assert "Guarde estes códigos" in response.content.decode()
        assert int(client.session["_auth_user_id"]) == professor.pk
        assert two_factor.is_enabled(professor)

    def test_policy_does_not_affect_other_roles(self, client, org):
        require_for(Role.LAB_PROFESSOR, two_factor_=True)
        org.common.set_password(PASSWORD)
        org.common.save()
        assert self.login(client, org.common).url == reverse("core:home")


class TestManagement:
    def test_enable_from_profile(self, client):
        user = UserFactory()
        client.force_login(user)
        client.get(reverse("accounts:two_factor_enable"))
        device = two_factor.current_device(user)
        response = client.post(
            reverse("accounts:two_factor_enable"), {"code": current_code(device)}
        )
        assert "Guarde estes códigos" in response.content.decode()
        assert two_factor.is_enabled(user)

    def test_disable_requires_valid_code(self, client):
        user = UserFactory()
        device, _ = enable(user)
        client.force_login(user)
        client.post(reverse("accounts:two_factor_disable"), {"code": "000000"})
        assert two_factor.is_enabled(user)
        client.post(reverse("accounts:two_factor_disable"), {"code": current_code(device, 1)})
        assert not two_factor.is_enabled(user)

    def test_regenerate_codes(self, client):
        user = UserFactory()
        _, codes = enable(user)
        client.force_login(user)
        response = client.post(reverse("accounts:two_factor_recovery_codes"), {"code": codes[0]})
        assert "Guarde estes códigos" in response.content.decode()
        assert two_factor.unused_recovery_codes(user) == 10

    def test_manage_page(self, client):
        client.force_login(UserFactory())
        assert client.get(reverse("accounts:two_factor_manage")).status_code == 200
