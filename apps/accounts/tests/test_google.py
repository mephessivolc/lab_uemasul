"""Login com Google institucional, sem acesso à rede: o retorno do Google é
simulado montando o SocialLogin que o allauth receberia."""

import pytest
from allauth.core.context import request_context
from allauth.socialaccount.adapter import get_adapter
from allauth.socialaccount.internal.flows.login import complete_login
from allauth.socialaccount.models import SocialAccount
from django.contrib.auth.middleware import AuthenticationMiddleware
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory
from django.urls import reverse

from apps.accounts.models import LoginPolicy, User
from apps.organization.models import Role

from .factories import UserFactory

pytestmark = pytest.mark.django_db
PASSWORD = "senha-de-teste-123"


@pytest.fixture(autouse=True)
def google_enabled(settings):
    settings.GOOGLE_LOGIN_ENABLED = True
    settings.GOOGLE_ALLOWED_DOMAIN = "uemasul.edu.br"
    settings.SOCIALACCOUNT_PROVIDERS = {
        "google": {"APPS": [{"client_id": "teste", "secret": "teste", "key": ""}]}
    }


def google_login(email, *, uid="google-123", hd="uemasul.edu.br", verified=True, name="Ana Souza"):
    """Dados que o Google devolve (claims do OpenID Connect)."""
    first, _, last = name.partition(" ")
    claims = {
        "sub": uid,
        "email": email,
        "email_verified": verified,
        "name": name,
        "given_name": first,
        "family_name": last,
    }
    if hd:
        claims["hd"] = hd
    return {"claims": claims, "process": "login"}


def make_request(user=None):
    request = RequestFactory().get("/contas/google/login/callback/")
    for middleware in (SessionMiddleware, AuthenticationMiddleware, MessageMiddleware):
        middleware(lambda r: None).process_request(request)
    if user is not None:
        request.user = user
    return request


def run(login, user=None):
    request = make_request(user)
    with request_context(request):
        provider = get_adapter().get_provider(request, "google")
        sociallogin = provider.sociallogin_from_response(request, login["claims"])
        sociallogin.state = {"process": login["process"]}
        response = complete_login(request, sociallogin)
    return request, response


def logged_user_id(request):
    return request.session.get("_auth_user_id")


class TestDomainRules:
    @pytest.mark.parametrize(
        "kwargs",
        [
            {"email": "ana@gmail.com", "hd": None},
            {"email": "ana@uemasul.edu.br", "hd": "outro.edu.br"},
            {"email": "ana@uemasul.edu.br", "verified": False},
        ],
    )
    def test_rejects_non_institutional_or_unverified(self, kwargs):
        UserFactory(email=kwargs["email"])
        request, response = run(google_login(**kwargs))
        assert response.status_code == 403
        assert logged_user_id(request) is None


class TestExistingUser:
    def test_same_email_links_and_logs_in(self):
        user = UserFactory(email="Ana@UEMASUL.edu.br")
        request, response = run(google_login("ana@uemasul.edu.br"))
        assert response.status_code == 302
        assert int(logged_user_id(request)) == user.pk
        assert SocialAccount.objects.filter(user=user, provider="google").exists()

    def test_linked_account_logs_in_next_time(self):
        user = UserFactory(email="ana@uemasul.edu.br")
        run(google_login("ana@uemasul.edu.br"))
        request, _ = run(google_login("ana@uemasul.edu.br"))
        assert int(logged_user_id(request)) == user.pk

    def test_inactive_user_is_denied(self):
        UserFactory(email="ana@uemasul.edu.br", is_active=False)
        request, response = run(google_login("ana@uemasul.edu.br"))
        assert response.status_code == 403
        assert logged_user_id(request) is None

    def test_google_login_is_not_blocked_by_policies(self, org):
        LoginPolicy.objects.filter(role=Role.LAB_PROFESSOR).update(
            require_google=True, require_two_factor=True
        )
        org.professor_fis_1.email = "prof@uemasul.edu.br"
        org.professor_fis_1.save()
        request, _ = run(google_login("prof@uemasul.edu.br"))
        assert int(logged_user_id(request)) == org.professor_fis_1.pk

    def test_manual_link_from_profile(self):
        user = UserFactory(email="pessoal@gmail.com")
        login = google_login("ana@uemasul.edu.br")
        login["process"] = "connect"
        run(login, user=user)
        assert SocialAccount.objects.filter(user=user, provider="google").exists()


class TestFirstAccess:
    def start(self, client, email="nova@uemasul.edu.br"):
        request, response = run(google_login(email, name="Nova Pessoa"))
        assert response.url == reverse("socialaccount_signup")
        session = client.session
        session["socialaccount_sociallogin"] = request.session["socialaccount_sociallogin"]
        session.save()

    def form(self, **overrides):
        data = {
            "full_name": "Nova Pessoa",
            "cpf": "111.444.777-35",
            "phone": "(99) 98888-7777",
            "nickname": "Nova",
            "academic_number": "",
            "workplace": "",
            "accept_terms": "on",
        }
        data.update(overrides)
        return data

    def test_signup_form_prefills_google_data(self, client):
        self.start(client)
        content = client.get(reverse("socialaccount_signup")).content.decode()
        assert "nova@uemasul.edu.br" in content
        assert "Nova Pessoa" in content

    def test_completes_registration_as_pending(self, client):
        self.start(client)
        response = client.post(reverse("socialaccount_signup"), self.form())
        assert response.status_code == 302
        user = User.objects.get(cpf="11144477735")
        assert user.email == "nova@uemasul.edu.br"
        assert user.cpf == "11144477735"
        assert not user.is_confirmed
        assert not user.has_usable_password()
        assert user.terms_accepted_at is not None
        assert user.get_short_name() == "Nova"
        assert SocialAccount.objects.filter(user=user, provider="google").exists()
        assert int(client.session["_auth_user_id"]) == user.pk

    def test_email_cannot_be_changed(self, client):
        self.start(client)
        client.post(reverse("socialaccount_signup"), self.form(email="outro@uemasul.edu.br"))
        assert User.objects.get(cpf="11144477735").email == "nova@uemasul.edu.br"

    def test_cpf_in_use_is_rejected(self, client):
        UserFactory(cpf="11144477735")
        self.start(client)
        response = client.post(reverse("socialaccount_signup"), self.form())
        assert "Já existe um cadastro com este CPF" in response.content.decode()
        assert not User.objects.filter(email="nova@uemasul.edu.br").exists()

    def test_terms_are_required(self, client):
        self.start(client)
        response = client.post(reverse("socialaccount_signup"), self.form(accept_terms=""))
        assert "aceitar o termo" in response.content.decode()


class TestPasswordLoginWhenGoogleRequired:
    def test_password_login_blocked_with_message(self, client, org):
        LoginPolicy.objects.filter(role=Role.LAB_PROFESSOR).update(require_google=True)
        org.professor_fis_1.set_password(PASSWORD)
        org.professor_fis_1.save()
        response = client.post(
            reverse("accounts:login"),
            {"username": org.professor_fis_1.email, "password": PASSWORD},
        )
        assert response.status_code == 200
        assert "exige entrar com a conta Google" in response.content.decode()
        assert "_auth_user_id" not in client.session

    def test_requirement_ignored_while_google_not_configured(self, client, org, settings):
        settings.GOOGLE_LOGIN_ENABLED = False
        LoginPolicy.objects.filter(role=Role.LAB_PROFESSOR).update(require_google=True)
        org.professor_fis_1.set_password(PASSWORD)
        org.professor_fis_1.save()
        response = client.post(
            reverse("accounts:login"),
            {"username": org.professor_fis_1.email, "password": PASSWORD},
        )
        assert response.status_code == 302

    def test_most_restrictive_policy_applies(self, client, org):
        # Bolsista de curso que também é professor: vale a exigência do professor.
        from apps.organization.tests.factories import grant

        LoginPolicy.objects.filter(role=Role.LAB_PROFESSOR).update(require_google=True)
        grant(org.course_assistant_physics, Role.LAB_PROFESSOR, org.lab_fis_2)
        org.course_assistant_physics.set_password(PASSWORD)
        org.course_assistant_physics.save()
        response = client.post(
            reverse("accounts:login"),
            {"username": org.course_assistant_physics.email, "password": PASSWORD},
        )
        assert response.status_code == 200


def test_external_roles_cannot_require_google():
    from django.db import IntegrityError, transaction

    with pytest.raises(IntegrityError), transaction.atomic():
        LoginPolicy.objects.filter(role=Role.CENTER_ASSISTANT).update(require_google=True)


def test_login_page_shows_google_button(client):
    content = client.get(reverse("accounts:login")).content.decode()
    assert reverse("google_login") in content


def test_login_page_hides_google_button_when_not_configured(client, settings):
    settings.GOOGLE_LOGIN_ENABLED = False
    content = client.get(reverse("accounts:login")).content.decode()
    assert reverse("google_login") not in content


def test_profile_offers_link_and_shows_linked_account(client):
    user = UserFactory(email="ana@uemasul.edu.br")
    client.force_login(user)
    assert "Vincular conta Google" in client.get(reverse("accounts:profile")).content.decode()
    run(google_login("ana@uemasul.edu.br"))
    content = client.get(reverse("accounts:profile")).content.decode()
    assert "Vinculada: ana@uemasul.edu.br" in content
