import re

import pytest
from django.core import mail
from django.urls import reverse

from apps.accounts.models import Profile, User

from .factories import UserFactory

pytestmark = pytest.mark.django_db

PASSWORD = "senha-de-teste-123"
NEW_PASSWORD = "Nova-senha-forte-2026"


def signup_data(**overrides):
    data = {
        "full_name": "Ana Souza",
        "cpf": "111.444.777-35",
        "email": "ana@exemplo.com",
        "phone": "(99) 98888-7777",
        "nickname": "Aninha",
        "academic_number": "2026123",
        "workplace": "",
        "password1": NEW_PASSWORD,
        "password2": NEW_PASSWORD,
        "accept_terms": "on",
    }
    data.update(overrides)
    return data


def extract_link(message):
    return re.search(r"https?://\S+", message.body).group(0)


class TestLoginLogout:
    def test_login_page(self, client):
        response = client.get(reverse("accounts:login"))
        assert response.status_code == 200
        assert "E-mail ou CPF" in response.content.decode()

    def test_login_with_cpf_redirects_home(self, client):
        UserFactory(cpf="52998224725", password=PASSWORD)
        response = client.post(
            reverse("accounts:login"), {"username": "529.982.247-25", "password": PASSWORD}
        )
        assert response.status_code == 302
        assert response.url == reverse("core:home")

    def test_logout_requires_post(self, client):
        client.force_login(UserFactory())
        assert client.get(reverse("accounts:logout")).status_code == 405
        client.post(reverse("accounts:logout"))
        assert "_auth_user_id" not in client.session


class TestSignUp:
    def test_creates_pending_user_with_profile_and_terms(self, client):
        response = client.post(reverse("accounts:signup"), signup_data())
        assert response.status_code == 302
        user = User.objects.get(email="ana@exemplo.com")
        assert user.cpf == "11144477735"
        assert not user.is_confirmed
        assert user.terms_accepted_at is not None
        assert user.profile.academic_number == "2026123"
        assert user.get_short_name() == "Aninha"
        assert int(client.session["_auth_user_id"]) == user.pk

    def test_nobody_is_notified(self, client):
        client.post(reverse("accounts:signup"), signup_data())
        assert mail.outbox == []

    @pytest.mark.parametrize(
        ("field", "value", "message"),
        [
            ("cpf", "111.111.111-11", "CPF inválido"),
            ("email", "nao-e-email", "endereço de email"),
            ("password2", "diferente-123", "não coincidem"),
            ("accept_terms", "", "aceitar o termo"),
            ("phone", "123", "DDD"),
        ],
    )
    def test_validation_errors(self, client, field, value, message):
        response = client.post(reverse("accounts:signup"), signup_data(**{field: value}))
        assert response.status_code == 200
        assert message in response.content.decode()
        assert not User.objects.filter(cpf="11144477735").exists()

    def test_active_cpf_is_rejected(self, client):
        UserFactory(cpf="11144477735")
        response = client.post(reverse("accounts:signup"), signup_data())
        assert "Já existe um cadastro com este CPF" in response.content.decode()

    def test_email_in_use_is_rejected(self, client):
        UserFactory(email="ANA@exemplo.com")
        response = client.post(reverse("accounts:signup"), signup_data())
        assert "Já existe um cadastro com este e-mail" in response.content.decode()

    def test_inactive_cpf_reactivates_same_record(self, client):
        old = UserFactory(cpf="11144477735", is_active=False, is_confirmed=True)
        client.post(reverse("accounts:signup"), signup_data())
        old.refresh_from_db()
        assert old.is_active
        assert not old.is_confirmed  # reativação volta a exigir confirmação
        assert old.email == "ana@exemplo.com"
        assert old.check_password(NEW_PASSWORD)
        assert User.objects.filter(cpf="11144477735").count() == 1


class TestProfile:
    def test_requires_login(self, client):
        response = client.get(reverse("accounts:profile"))
        assert response.status_code == 302
        assert reverse("accounts:login") in response.url

    def test_updates_own_data_but_not_cpf(self, client):
        user = UserFactory(cpf="52998224725")
        client.force_login(user)
        data = signup_data(cpf="111.444.777-35", full_name="Nome Novo", workplace="Bloco B")
        response = client.post(reverse("accounts:profile"), data)
        assert response.status_code == 302
        user.refresh_from_db()
        assert user.full_name == "Nome Novo"
        assert user.cpf == "52998224725"
        assert Profile.objects.get(user=user).workplace == "Bloco B"

    def test_email_of_another_user_is_rejected(self, client):
        UserFactory(email="ana@exemplo.com")
        client.force_login(UserFactory())
        response = client.post(reverse("accounts:profile"), signup_data())
        assert "Já existe um cadastro com este e-mail" in response.content.decode()


class TestPasswords:
    def test_change_password(self, client):
        user = UserFactory(password=PASSWORD)
        client.force_login(user)
        response = client.post(
            reverse("accounts:password_change"),
            {
                "old_password": PASSWORD,
                "new_password1": NEW_PASSWORD,
                "new_password2": NEW_PASSWORD,
            },
        )
        assert response.status_code == 302
        user.refresh_from_db()
        assert user.check_password(NEW_PASSWORD)

    def test_reset_sends_email_in_portuguese_and_link_works(self, client):
        user = UserFactory(email="ana@exemplo.com")
        client.post(reverse("accounts:password_reset"), {"email": "ANA@exemplo.com"})
        assert len(mail.outbox) == 1
        message = mail.outbox[0]
        assert "Redefinição de senha" in message.subject
        link = extract_link(message)
        response = client.get(link, follow=True)
        form_url = response.redirect_chain[-1][0]
        client.post(form_url, {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
        user.refresh_from_db()
        assert user.check_password(NEW_PASSWORD)

    def test_unknown_email_sends_nothing_but_same_page(self, client):
        response = client.post(reverse("accounts:password_reset"), {"email": "x@exemplo.com"})
        assert response.status_code == 302
        assert mail.outbox == []


class TestPendingRegistrations:
    def test_anonymous_is_sent_to_login(self, client):
        response = client.get(reverse("accounts:pending_list"))
        assert response.status_code == 302

    def test_common_user_gets_403(self, client, org):
        client.force_login(org.common)
        assert client.get(reverse("accounts:pending_list")).status_code == 403

    def test_staff_lists_and_confirms(self, client, org):
        pending = UserFactory(full_name="Pessoa Pendente", is_confirmed=False)
        client.force_login(org.course_assistant_physics)
        response = client.get(reverse("accounts:pending_list"), {"q": "pendente"})
        assert "Pessoa Pendente" in response.content.decode()
        assert pending.cpf not in response.content.decode()  # CPF aparece mascarado
        client.post(reverse("accounts:confirm_registration", args=[pending.pk]))
        pending.refresh_from_db()
        assert pending.is_confirmed
        assert pending.confirmed_by == org.course_assistant_physics

    def test_common_user_cannot_confirm(self, client, org):
        pending = UserFactory(is_confirmed=False)
        client.force_login(org.common)
        response = client.post(reverse("accounts:confirm_registration", args=[pending.pk]))
        assert response.status_code == 403
        pending.refresh_from_db()
        assert not pending.is_confirmed


class TestStaffRegistration:
    @pytest.mark.parametrize("name", ["common", "course_assistant_physics", "center_director_a"])
    def test_forbidden_for_others(self, client, org, name):
        client.force_login(getattr(org, name))
        assert client.get(reverse("accounts:register_user")).status_code == 403

    def test_lab_assistant_registers_and_user_sets_password(self, client, org):
        client.force_login(org.lab_assistant_fis_1)
        data = {
            k: v
            for k, v in signup_data().items()
            if k not in ("password1", "password2", "accept_terms")
        }
        response = client.post(reverse("accounts:register_user"), data)
        assert response.status_code == 302
        user = User.objects.get(email="ana@exemplo.com")
        assert user.is_confirmed
        assert user.confirmed_by == org.lab_assistant_fis_1
        assert not user.has_usable_password()

        assert len(mail.outbox) == 1
        assert "defina sua senha" in mail.outbox[0].subject
        client.logout()
        response = client.get(extract_link(mail.outbox[0]), follow=True)
        client.post(
            response.redirect_chain[-1][0],
            {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
        )
        assert client.login(username="ana@exemplo.com", password=NEW_PASSWORD)

    def test_user_without_password_can_use_reset(self, client, org):
        UserFactory(email="semsenha@exemplo.com", password=None)
        User.objects.filter(email="semsenha@exemplo.com").update(password="!")
        client.post(reverse("accounts:password_reset"), {"email": "semsenha@exemplo.com"})
        assert len(mail.outbox) == 1


class TestNavbar:
    def test_anonymous_sees_login_and_signup(self, client):
        content = client.get(reverse("core:home")).content.decode()
        assert reverse("accounts:login") in content
        assert reverse("accounts:signup") in content

    def test_links_follow_permissions(self, client, org):
        client.force_login(org.lab_assistant_fis_1)
        content = client.get(reverse("core:home")).content.decode()
        assert reverse("accounts:pending_list") in content
        assert reverse("accounts:register_user") in content

        client.force_login(org.common)
        content = client.get(reverse("core:home")).content.decode()
        assert reverse("accounts:pending_list") not in content
        assert reverse("accounts:logout") in content

    def test_unconfirmed_user_sees_notice(self, client):
        client.force_login(UserFactory(is_confirmed=False))
        assert "ainda não foi confirmado" in client.get(reverse("core:home")).content.decode()


@pytest.mark.parametrize(
    "name",
    [
        "accounts:login",
        "accounts:signup",
        "accounts:terms",
        "accounts:password_reset",
        "accounts:password_reset_done",
        "accounts:password_reset_complete",
    ],
)
def test_public_pages_render(client, name):
    assert client.get(reverse(name)).status_code == 200


@pytest.mark.parametrize(
    "name",
    [
        "accounts:profile",
        "accounts:password_change",
        "accounts:pending_list",
        "accounts:register_user",
    ],
)
def test_staff_pages_render(client, org, name):
    client.force_login(org.professor_fis_1)
    assert client.get(reverse(name)).status_code == 200


def test_invalid_reset_link_page(client):
    response = client.get(reverse("accounts:password_reset_confirm", args=["MQ", "token-invalido"]))
    assert "inválido ou já expirou" in response.content.decode()
