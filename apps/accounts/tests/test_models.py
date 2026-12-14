import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.accounts.models import Profile, User

from .factories import UserFactory

pytestmark = pytest.mark.django_db


def make_user(**overrides):
    data = {
        "email": "Maria.Silva@Exemplo.com",
        "password": "senha-segura-123",
        "full_name": "Maria da Silva",
        "cpf": "529.982.247-25",
        "phone": "(99) 98888-7777",
    }
    data.update(overrides)
    return User.objects.create_user(**data)


class TestUserCreation:
    def test_normalizes_cpf_phone_and_email(self):
        user = make_user()
        assert user.cpf == "52998224725"
        assert user.phone == "99988887777"
        assert user.email == "maria.silva@exemplo.com"
        assert user.cpf_formatted == "529.982.247-25"
        assert user.cpf_masked == "***.982.247-**"
        assert user.phone_formatted == "(99) 98888-7777"

    def test_new_user_is_active_and_not_confirmed(self):
        user = make_user()
        assert user.is_active
        assert not user.is_confirmed
        assert not user.is_staff

    def test_rejects_invalid_cpf(self):
        with pytest.raises(ValidationError):
            make_user(cpf="111.111.111-11")

    def test_cpf_is_unique(self):
        make_user()
        with pytest.raises(ValidationError):
            make_user(email="outra@exemplo.com")

    def test_email_is_unique_case_insensitive(self):
        make_user()
        with pytest.raises(ValidationError):
            make_user(cpf="11144477735", email="MARIA.SILVA@exemplo.com")

    def test_database_rejects_formatted_cpf(self):
        user = UserFactory()
        with pytest.raises(IntegrityError), transaction.atomic():
            User.objects.filter(pk=user.pk).update(cpf="52998a24725")

    def test_superuser_is_confirmed_staff(self):
        admin = User.objects.create_superuser(
            email="admin@exemplo.com",
            password="senha-segura-123",
            full_name="Administração",
            cpf="11144477735",
            phone="99988887777",
        )
        assert admin.is_superuser and admin.is_staff and admin.is_confirmed

    def test_login_with_password(self, client):
        make_user()
        assert client.login(username="maria.silva@exemplo.com", password="senha-segura-123")


class TestNoPhysicalDeletion:
    def test_user_cannot_be_deleted(self):
        user = UserFactory()
        with pytest.raises(PermissionError):
            user.delete()
        assert User.objects.filter(pk=user.pk).exists()


class TestProfile:
    def test_profile_is_optional_one_to_one(self):
        user = UserFactory()
        profile = Profile.objects.create(user=user, academic_number="2026001")
        assert user.profile == profile
        assert profile.workplace == ""

    def test_display(self):
        user = UserFactory(full_name="João Pereira", email="joao@exemplo.com")
        assert str(user) == "João Pereira (joao@exemplo.com)"
        assert user.get_short_name() == "João"
        user.nickname = "Jota"
        assert user.get_short_name() == "Jota"
