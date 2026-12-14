"""Matriz de permissões (seção 6) — bloco "Cadastro"."""

import pytest

from apps.accounts import policies
from apps.accounts.tests.factories import UserFactory
from apps.organization.tests.test_policies import EVERYONE

pytestmark = pytest.mark.django_db


def allowed(org, check):
    return {name for name in EVERYONE if check(getattr(org, name))}


def test_confirm_registration_any_staff_role(org):
    assert allowed(org, policies.can_confirm_registration) == set(EVERYONE) - {"common"}


def test_register_user_only_lab_staff_and_admin(org):
    assert allowed(org, policies.can_register_user) == {
        "admin",
        "professor_fis_1",
        "professor_b",
        "lab_assistant_fis_1",
    }


def test_edit_own_data_everyone_other_data_only_admin(org):
    target = UserFactory()
    for name in EVERYONE:
        user = getattr(org, name)
        assert policies.can_edit_user_data(user, user)
    assert allowed(org, lambda u: policies.can_edit_user_data(u, target)) == {"admin"}


def test_deactivate_only_admin_and_not_self(org):
    target = UserFactory()
    assert allowed(org, lambda u: policies.can_deactivate_user(u, target)) == {"admin"}
    assert not policies.can_deactivate_user(org.admin, org.admin)
