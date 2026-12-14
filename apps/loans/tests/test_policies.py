"""Matriz de permissões (seção 6) — bloco "Empréstimos"."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.loans import policies
from apps.loans.models import LabLoan, LoanStatus
from apps.organization.tests.test_policies import EVERYONE

from .helpers import equipment, request

pytestmark = pytest.mark.django_db


def allowed(org, check):
    return {name for name in EVERYONE if check(getattr(org, name))}


@pytest.fixture
def loan(org):
    return request(org.common, (equipment(org), 1)).lab_loans.get()


def test_everyone_not_blocked_can_request(org):
    assert allowed(org, policies.can_request) == set(EVERYONE)


def test_operate_is_lab_assistant_professor_and_admin(org, loan):
    assert allowed(org, lambda u: policies.can_operate(u, loan)) == {
        "admin",
        "professor_fis_1",
        "lab_assistant_fis_1",
    }


def test_approve_with_substitution_after_72h(org, loan):
    LabLoan.objects.filter(pk=loan.pk).update(status=LoanStatus.VERIFIED)
    loan.refresh_from_db()
    assert allowed(org, lambda u: policies.can_approve(u, loan)) == {"admin", "professor_fis_1"}
    loan.stage_started_at = timezone.now() - timedelta(hours=73)
    assert allowed(org, lambda u: policies.can_approve(u, loan)) == {
        "admin",
        "professor_fis_1",
        "course_director_physics",
    }


def test_view_scope(org, loan):
    assert allowed(org, lambda u: policies.can_view(u, loan)) == {
        "admin",
        "professor_fis_1",
        "lab_assistant_fis_1",
        "course_director_physics",
        "center_director_a",
        "common",
    }


def test_space_domain_assistants_do_not_handle_loans(org, loan):
    for user in (org.course_assistant_physics, org.center_assistant_a):
        assert not policies.can_operate(user, loan)
        assert not policies.can_approve(user, loan)
