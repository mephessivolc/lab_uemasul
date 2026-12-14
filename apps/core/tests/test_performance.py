"""Medidas de desempenho: consultas ao banco que não crescem com o volume de
dados, cache de permissões por requisição, busca e cache da lista pública."""

import pytest
from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.inventory.tests.factories import EquipmentFactory, stock
from apps.organization import policies
from apps.organization.models import Role
from apps.organization.tests.factories import grant

pytestmark = pytest.mark.django_db


def count_queries(client, url, **params):
    with CaptureQueriesContext(connection) as context:
        response = client.get(url, params)
    assert response.status_code == 200
    return len(context.captured_queries)


class TestQueriesDoNotGrowWithData:
    """Se uma tela fizer uma consulta por item (problema N+1), estes testes falham."""

    def test_equipment_list(self, client, org):
        client.force_login(org.lab_assistant_fis_1)
        for _ in range(3):
            stock(EquipmentFactory(laboratory=org.lab_fis_1), 2, org.admin)
        few = count_queries(client, reverse("inventory:list"))
        for lab in (org.lab_fis_1, org.lab_fis_2, org.lab_qui, org.lab_b):
            for _ in range(5):
                stock(EquipmentFactory(laboratory=lab), 2, org.admin)
        assert count_queries(client, reverse("inventory:list")) == few

    def test_lab_queue(self, client, org):
        from apps.loans.tests.helpers import equipment, request

        eq = equipment(org, quantity=50)
        client.force_login(org.lab_assistant_fis_1)
        request(org.common, (eq, 1))
        few = count_queries(client, reverse("loans:lab_queue"))
        for _ in range(10):
            request(org.common, (eq, 1))
        assert count_queries(client, reverse("loans:lab_queue")) == few


class TestPolicyCache:
    def test_roles_are_read_once_per_request(self, org, django_assert_num_queries):
        """Dentro de uma requisição, várias verificações de permissão do mesmo
        usuário fazem uma única consulta aos papéis."""
        token = policies._request_cache.set({})
        try:
            with django_assert_num_queries(1):
                policies.is_system_admin(org.professor_fis_1)
                policies.is_lab_professor(org.professor_fis_1, org.lab_fis_1)
                policies.is_lab_assistant(org.professor_fis_1, org.lab_fis_1)
                policies.is_course_director(org.professor_fis_1, org.physics)
                policies.has_any_role(org.professor_fis_1)
        finally:
            policies._request_cache.reset(token)

    def test_without_cache_each_check_queries(self, org, django_assert_num_queries):
        with django_assert_num_queries(2):
            policies.is_lab_professor(org.professor_fis_1, org.lab_fis_1)
            policies.is_lab_assistant(org.professor_fis_1, org.lab_fis_1)

    def test_no_cache_outside_requests(self, org):
        assert not policies.is_lab_professor(org.common, org.lab_fis_2)
        grant(org.common, Role.LAB_PROFESSOR, org.lab_fis_2)
        assert policies.is_lab_professor(org.common, org.lab_fis_2)

    def test_cache_is_cleared_when_roles_change(self, org):
        token = policies._request_cache.set({})
        try:
            assert not policies.is_lab_professor(org.common, org.lab_fis_2)
            grant(org.common, Role.LAB_PROFESSOR, org.lab_fis_2)
            assert policies.is_lab_professor(org.common, org.lab_fis_2)
        finally:
            policies._request_cache.reset(token)


class TestSearch:
    def test_ignores_accents_and_case(self, client, org):
        EquipmentFactory(laboratory=org.lab_fis_1, name="Kit de Óptica Geométrica")
        content = client.get(reverse("inventory:list"), {"q": "OPTICA geometrica"}).content
        assert "Kit de Óptica Geométrica" in content.decode()

    def test_search_text_follows_name_changes(self, org):
        eq = EquipmentFactory(laboratory=org.lab_fis_1, code="FIS-7", name="Balança")
        assert eq.search_text == "fis-7 balanca"
        eq.name = "Balança de precisão"
        eq.save(update_fields=["name"])
        eq.refresh_from_db()
        assert eq.search_text == "fis-7 balanca de precisao"


class TestPublicListCache:
    @pytest.fixture(autouse=True)
    def clean(self):
        cache.clear()
        yield
        cache.clear()

    @override_settings(PUBLIC_LIST_CACHE_SECONDS=60)
    def test_visitors_get_cached_page_without_queries(self, client, org):
        EquipmentFactory(laboratory=org.lab_fis_1, name="Primeiro")
        client.get(reverse("inventory:list"))
        EquipmentFactory(laboratory=org.lab_fis_1, name="Recém-cadastrado")
        with CaptureQueriesContext(connection) as context:
            content = client.get(reverse("inventory:list")).content.decode()
        assert len(context.captured_queries) == 0
        assert "Recém-cadastrado" not in content  # atualiza em até 60 segundos

    @override_settings(PUBLIC_LIST_CACHE_SECONDS=60)
    def test_logged_users_always_see_current_data(self, client, org):
        client.force_login(org.common)
        client.get(reverse("inventory:list"))
        EquipmentFactory(laboratory=org.lab_fis_1, name="Recém-cadastrado")
        assert "Recém-cadastrado" in client.get(reverse("inventory:list")).content.decode()


class TestEmailQueue:
    @override_settings(EMAIL_DELIVERY="queue")
    def test_emails_wait_for_the_scheduled_task(self, org, django_capture_on_commit_callbacks):
        from django.core import mail

        from apps.loans.tests.helpers import equipment, request
        from apps.notifications.models import MessageStatus, OutboundMessage
        from apps.notifications.services import deliver_pending

        with django_capture_on_commit_callbacks(execute=True):
            request(org.common, (equipment(org), 1))
        assert mail.outbox == []
        assert OutboundMessage.objects.get().status == MessageStatus.PENDING

        assert deliver_pending() == 1
        assert len(mail.outbox) == 1
        assert OutboundMessage.objects.get().status == MessageStatus.SENT
