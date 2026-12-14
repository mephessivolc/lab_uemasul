import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "url_name",
    [
        "admin:accounts_user_changelist",
        "admin:accounts_loginattempt_changelist",
        "admin:accounts_loginpolicy_changelist",
        "admin:accounts_twofactordevice_changelist",
        "admin:socialaccount_socialaccount_changelist",
    ],
)
def test_admin_pages_load(client, org, url_name):
    client.force_login(org.admin)
    assert client.get(reverse(url_name)).status_code == 200


def test_admin_edits_login_policy(client, org):
    from apps.accounts.models import LoginPolicy

    client.force_login(org.admin)
    policy = LoginPolicy.objects.get(role="LAB_PROFESSOR")
    url = reverse("admin:accounts_loginpolicy_change", args=[policy.pk])
    client.post(url, {"require_google": "on", "require_two_factor": "on"})
    policy.refresh_from_db()
    assert policy.require_google and policy.require_two_factor


def test_admin_rejects_google_requirement_for_external_roles(client, org):
    from apps.accounts.models import LoginPolicy

    client.force_login(org.admin)
    policy = LoginPolicy.objects.get(role="COURSE_ASSISTANT")
    url = reverse("admin:accounts_loginpolicy_change", args=[policy.pk])
    response = client.post(url, {"require_google": "on"})
    assert response.status_code == 200
    policy.refresh_from_db()
    assert not policy.require_google


def test_admin_user_change_page(client, org):
    client.force_login(org.admin)
    url = reverse("admin:accounts_user_change", args=[org.common.pk])
    assert client.get(url).status_code == 200
    assert client.get(reverse("admin:accounts_user_add")).status_code == 200
