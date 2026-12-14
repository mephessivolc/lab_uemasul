from decimal import Decimal
from unittest import mock

import pytest
from django.core import mail

from apps.inventory import services as inventory_services
from apps.inventory.models import MovementKind
from apps.inventory.tests.factories import category, unit
from apps.loans import services
from apps.loans.tests.helpers import advance, equipment, request
from apps.notifications.models import MessageStatus, OutboundMessage
from apps.notifications.services import retry_failed
from apps.organization.models import Role
from apps.organization.tests.factories import grant

pytestmark = pytest.mark.django_db


@pytest.fixture
def run(django_capture_on_commit_callbacks):
    """Executa uma ação e dispara os eventos publicados (como após o commit)."""

    def runner(action, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return action(*args, **kwargs)

    return runner


def recipients_of(subject_part):
    return {m.to[0] for m in mail.outbox if subject_part in m.subject}


class TestLoanEmails:
    def test_request_goes_to_lab_assistants(self, run, org):
        run(request, org.common, (equipment(org), 1))
        assert recipients_of("verificar disponibilidade") == {org.lab_assistant_fis_1.email}

    def test_lab_without_staff_falls_back_to_substitute(self, run, org):
        run(request, org.common, (equipment(org, org.lab_fis_2), 1))
        assert recipients_of("verificar disponibilidade") == {org.course_director_physics.email}

    def test_each_step_notifies_the_next_actor(self, run, org):
        loan = run(request, org.common, (equipment(org), 2)).lab_loans.get()
        mail.outbox.clear()
        run(services.verify, org.lab_assistant_fis_1, loan)
        assert recipients_of("Aprovação pendente") == {org.professor_fis_1.email}
        item = loan.items.get()
        run(
            services.approve,
            org.professor_fis_1,
            loan,
            quantities={item.pk: 1},
            justification="Só uma unidade livre",
        )
        assert recipients_of("separar material") == {org.lab_assistant_fis_1.email}
        run(services.separate, org.lab_assistant_fis_1, loan, confirm_registration=True)
        final = [m for m in mail.outbox if "foi aprovado" in m.subject]
        assert [m.to for m in final] == [[org.common.email]]
        body = final[0].body
        assert "Só uma unidade livre" in body
        assert f"/emprestimos/{loan.pk}/termo.pdf" in body
        assert "cadastro no sistema também foi confirmado" in body

    def test_requester_is_not_told_about_intermediate_steps(self, run, org):
        loan = run(request, org.common, (equipment(org), 1)).lab_loans.get()
        run(services.verify, org.lab_assistant_fis_1, loan)
        run(services.approve, org.professor_fis_1, loan)
        assert org.common.email not in {m.to[0] for m in mail.outbox}

    def test_rejection_reaches_requester_and_team(self, run, org):
        loan = run(request, org.common, (equipment(org), 1)).lab_loans.get()
        mail.outbox.clear()
        run(services.reject, org.lab_assistant_fis_1, loan, reason="Em manutenção")
        requester_mail = [m for m in mail.outbox if m.to == [org.common.email]][0]
        assert "Em manutenção" in requester_mail.body
        assert recipients_of("Reprovado") == {
            org.lab_assistant_fis_1.email,
            org.professor_fis_1.email,
        }

    def test_occurrence_and_block(self, run, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "CHECKED_OUT")
        mail.outbox.clear()
        run(
            services.register_return,
            org.lab_assistant_fis_1,
            loan,
            results={loan.items.get().pk: {"damaged": 1}},
            occurrence_description="Quebrou",
        )
        assert recipients_of("Ocorrência") == {org.professor_fis_1.email}
        assert recipients_of("suspensas") == {org.common.email}
        assert recipients_of("Usuário bloqueado") == {org.professor_fis_1.email}
        from apps.loans.models import UserBlock

        run(services.release_block, org.professor_fis_1, UserBlock.objects.get(), memo="Pago")
        assert recipients_of("liberadas") == {org.common.email}

    def test_text_is_not_html_escaped(self, run, org):
        run(request, org.common, (equipment(org), 1), purpose="P&D <laser>")
        body = [m for m in mail.outbox if "verificar" in m.subject][0].body
        assert "P&D <laser>" in body


class TestInventoryEmails:
    def test_pending_change_and_decision(self, run, org):
        eq = equipment(org)
        change, _ = run(
            inventory_services.change_stock,
            org.lab_assistant_fis_1,
            eq,
            MovementKind.ENTRY,
            2,
            note="Compra",
        )
        assert recipients_of("Alteração de equipamento pendente") == {org.professor_fis_1.email}
        run(
            inventory_services.decide_change,
            org.professor_fis_1,
            change,
            approve=False,
            reason="Nota fiscal ausente",
        )
        decided = [m for m in mail.outbox if m.to == [org.lab_assistant_fis_1.email]][-1]
        assert "recusada" in decided.subject and "Nota fiscal ausente" in decided.body

    def test_transfer_flow(self, run, org):
        grant(org.professor_b, Role.LAB_PROFESSOR, org.lab_qui)
        source = equipment(org)
        transfer = run(
            inventory_services.request_transfer,
            org.professor_b,
            source,
            org.lab_qui,
            2,
            justification="Aula",
        )
        assert recipients_of("Transferência solicitada") == {org.professor_fis_1.email}
        run(inventory_services.decide_transfer, org.professor_fis_1, transfer, approve=True)
        assert org.professor_b.email in recipients_of("Transferência aprovada")
        # Entrega física: operadores dos dois laboratórios (Química sem bolsista → professor).
        assert recipients_of("combinar a entrega") == {
            org.lab_assistant_fis_1.email,
            org.professor_b.email,
        }

    def test_low_stock_only_when_crossing_the_minimum(self, run, org):
        alcohol = equipment(
            org,
            quantity="3",
            category=category("CONSUMABLE"),
            unit=unit("L"),
            min_stock=Decimal("1"),
        )
        run(inventory_services.record_movement, org.admin, alcohol, MovementKind.COMMIT, "1.5")
        assert not recipients_of("Estoque baixo")
        run(inventory_services.record_movement, org.admin, alcohol, MovementKind.COMMIT, "0.6")
        assert recipients_of("Estoque baixo") == {
            org.lab_assistant_fis_1.email,
            org.professor_fis_1.email,
        }
        mail.outbox.clear()
        run(inventory_services.record_movement, org.admin, alcohol, MovementKind.COMMIT, "0.2")
        assert not recipients_of("Estoque baixo")


class TestDeliveryLog:
    def test_messages_are_logged(self, run, org):
        run(request, org.common, (equipment(org), 1))
        message = OutboundMessage.objects.get(event="loan.requested")
        assert message.status == MessageStatus.SENT
        assert message.recipient == org.lab_assistant_fis_1

    def test_failures_are_retried(self, run, org):
        with mock.patch("apps.notifications.services.send_mail", side_effect=OSError("SMTP fora")):
            run(request, org.common, (equipment(org), 1))
        message = OutboundMessage.objects.get(event="loan.requested")
        assert message.status == MessageStatus.FAILED and "SMTP fora" in message.last_error
        assert retry_failed() == 1
        message.refresh_from_db()
        assert message.status == MessageStatus.SENT and message.attempts == 2

    def test_welcome_email_is_logged(self, client, org):
        client.force_login(org.lab_assistant_fis_1)
        client.post(
            "/usuarios/novo/",
            {
                "full_name": "Ana Souza",
                "cpf": "111.444.777-35",
                "email": "ana@exemplo.com",
                "phone": "(99) 98888-7777",
                "nickname": "",
                "academic_number": "",
                "workplace": "",
            },
        )
        assert OutboundMessage.objects.filter(event="account.welcome").exists()
