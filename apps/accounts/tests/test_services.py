import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts import services
from apps.accounts.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_staff_confirms_and_is_recorded(org):
    pending = UserFactory(is_confirmed=False)
    services.confirm_registration(org.course_assistant_physics, pending)
    pending.refresh_from_db()
    assert pending.is_confirmed
    assert pending.confirmed_by == org.course_assistant_physics
    assert pending.confirmed_at is not None


def test_common_user_cannot_confirm(org):
    with pytest.raises(PermissionDenied):
        services.confirm_registration(org.common, UserFactory(is_confirmed=False))


def test_confirming_twice_keeps_first_record(org):
    pending = UserFactory(is_confirmed=False)
    services.confirm_registration(org.professor_fis_1, pending)
    services.confirm_registration(org.lab_assistant_fis_1, pending)
    pending.refresh_from_db()
    assert pending.confirmed_by == org.professor_fis_1


def test_inactive_user_cannot_be_confirmed(org):
    with pytest.raises(ValidationError):
        services.confirm_registration(org.admin, UserFactory(is_confirmed=False, is_active=False))
