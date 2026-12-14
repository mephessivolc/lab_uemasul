"""Matriz de permissões (seção 6) — bloco "Inventário"."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.inventory import policies
from apps.inventory.models import EquipmentChangeRequest, TransferRequest
from apps.organization.models import Role
from apps.organization.tests.factories import grant
from apps.organization.tests.test_policies import EVERYONE

from .factories import EquipmentFactory

pytestmark = pytest.mark.django_db


def allowed(org, check):
    return {name for name in EVERYONE if check(getattr(org, name))}


def test_location_only_lab_staff(org):
    assert allowed(org, lambda u: policies.can_view_location(u, org.lab_fis_1)) == {
        "admin",
        "professor_fis_1",
        "lab_assistant_fis_1",
    }


def test_manage_equipment(org):
    # Laboratório com professor: bolsista (pendente), professor e ADM.
    assert allowed(org, lambda u: policies.can_manage_equipment(u, org.lab_fis_1)) == {
        "admin",
        "professor_fis_1",
        "lab_assistant_fis_1",
    }
    # Sem professor: o diretor de curso substitui.
    assert allowed(org, lambda u: policies.can_manage_equipment(u, org.lab_fis_2)) == {
        "admin",
        "course_director_physics",
    }
    # Sem professor e sem diretor de curso: diretor de centro.
    assert allowed(org, lambda u: policies.can_manage_equipment(u, org.lab_qui)) == {
        "admin",
        "center_director_a",
    }


def test_assistant_changes_are_pending(org):
    assert not policies.applies_directly(org.lab_assistant_fis_1, org.lab_fis_1)
    assert policies.applies_directly(org.professor_fis_1, org.lab_fis_1)


def test_deactivate_and_write_off(org):
    assert allowed(org, lambda u: policies.can_deactivate(u, org.lab_fis_1)) == {
        "admin",
        "professor_fis_1",
    }


def test_decide_change_with_intervention_window(org):
    change = EquipmentChangeRequest(laboratory=org.lab_fis_1, created_at=timezone.now())
    assert allowed(org, lambda u: policies.can_decide_change(u, change)) == {
        "admin",
        "professor_fis_1",
    }
    change.created_at = timezone.now() - timedelta(hours=73)
    assert allowed(org, lambda u: policies.can_decide_change(u, change)) == {
        "admin",
        "professor_fis_1",
        "course_director_physics",
    }


def test_transfer_request_only_destination_professor(org):
    assert allowed(org, lambda u: policies.can_request_transfer(u, org.lab_fis_1)) == {
        "admin",
        "professor_fis_1",
    }


def test_transfer_decision_excludes_center_director(org):
    grant(org.professor_b, Role.LAB_PROFESSOR, org.lab_fis_2)
    source = EquipmentFactory(laboratory=org.lab_qui)  # Química: sem professor nem diretor
    transfer = TransferRequest(
        source_equipment=source,
        destination_laboratory=org.lab_fis_2,
        created_at=timezone.now() - timedelta(hours=100),
    )
    assert allowed(org, lambda u: policies.can_decide_transfer(u, transfer)) == {"admin"}


def test_import_only_professor_and_admin(org):
    assert allowed(org, lambda u: policies.can_import(u, org.lab_fis_1)) == {
        "admin",
        "professor_fis_1",
    }


def test_records_follow_report_scope(org):
    assert allowed(org, lambda u: policies.can_view_records(u, org.lab_fis_1)) == {
        "admin",
        "professor_fis_1",
        "lab_assistant_fis_1",
        "course_director_physics",
        "center_director_a",
    }
