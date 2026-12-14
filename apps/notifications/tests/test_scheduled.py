from datetime import timedelta

import pytest
from django.core import mail
from django.core.management import call_command
from django.utils import timezone

from apps.inventory import services as inventory_services
from apps.inventory.models import MovementKind, RequestStatus, TransferRequest
from apps.loans.models import LabLoan, LoanStatus, UserBlock
from apps.loans.tests.helpers import advance, age, equipment, request
from apps.notifications import scheduled
from apps.organization.models import Role
from apps.organization.tests.factories import grant

pytestmark = pytest.mark.django_db


def subjects():
    return [m.subject for m in mail.outbox]


class TestStageReminders:
    def test_48h_and_72h_reminders_once(self, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "VERIFIED")
        now = timezone.now()
        age(loan, hours=47)
        assert scheduled.loan_stage_reminders(now) == 0
        age(loan, hours=49)
        assert scheduled.loan_stage_reminders(now) == 1
        assert [m.to for m in mail.outbox] == [[org.professor_fis_1.email]]
        assert scheduled.loan_stage_reminders(now) == 0  # não repete

        mail.outbox.clear()
        age(loan, hours=73)
        scheduled.loan_stage_reminders(timezone.now())
        assert {m.to[0] for m in mail.outbox} == {
            org.professor_fis_1.email,
            org.course_director_physics.email,
        }
        assert "diretor de curso também pode decidir" in mail.outbox[0].body

    def test_new_stage_restarts_reminders(self, org):
        loan = request(org.common, (equipment(org), 1)).lab_loans.get()
        age(loan, hours=50)
        scheduled.loan_stage_reminders(timezone.now())
        advance(org, loan, "VERIFIED")
        age(loan, hours=50)
        mail.outbox.clear()
        assert scheduled.loan_stage_reminders(timezone.now()) == 1

    def test_change_and_transfer_reminders(self, org):
        eq = equipment(org)
        change, _ = inventory_services.change_stock(
            org.lab_assistant_fis_1, eq, MovementKind.ENTRY, 1, note="x"
        )
        grant(org.professor_b, Role.LAB_PROFESSOR, org.lab_qui)
        transfer = inventory_services.request_transfer(
            org.professor_b, eq, org.lab_qui, 1, justification="x"
        )
        past = timezone.now() - timedelta(hours=49)
        type(change).objects.filter(pk=change.pk).update(created_at=past)
        TransferRequest.objects.filter(pk=transfer.pk).update(created_at=past)
        now = timezone.now()
        assert scheduled.change_reminders(now) == 1
        assert scheduled.transfer_reminders(now) == 1


class TestDueDates:
    def test_reminder_two_days_before(self, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "CHECKED_OUT")
        today = timezone.localdate()
        LabLoan.objects.filter(pk=loan.pk).update(due_date=today + timedelta(days=2))
        assert scheduled.due_reminders(today) == 1
        assert scheduled.due_reminders(today) == 0
        assert mail.outbox[0].to == [org.common.email]

    @pytest.mark.parametrize(("days", "expected"), [(1, 1), (2, 0), (3, 0), (4, 1), (7, 1)])
    def test_overdue_every_three_days(self, org, days, expected):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "CHECKED_OUT")
        today = timezone.localdate()
        LabLoan.objects.filter(pk=loan.pk).update(due_date=today - timedelta(days=days))
        assert scheduled.due_reminders(today) == expected
        if expected:
            assert {m.to[0] for m in mail.outbox} == {
                org.common.email,
                org.lab_assistant_fis_1.email,
            }


class TestRunAll:
    def test_runs_every_routine(self, org):
        a = equipment(org)
        stale = request(org.common, (a, 1)).lab_loans.get()
        age(stale, hours=121)
        late = advance(org, request(org.lab_assistant_fis_1, (a, 1)).lab_loans.get(), "CHECKED_OUT")
        LabLoan.objects.filter(pk=late.pk).update(due_date=timezone.localdate() - timedelta(days=1))
        grant(org.professor_b, Role.LAB_PROFESSOR, org.lab_qui)
        transfer = inventory_services.request_transfer(
            org.professor_b, a, org.lab_qui, 1, justification="x"
        )
        TransferRequest.objects.filter(pk=transfer.pk).update(
            created_at=timezone.now() - timedelta(hours=121)
        )

        results = scheduled.run_all()

        assert results["pedidos expirados"] == 1
        assert results["transferências expiradas"] == 1
        assert results["bloqueios por atraso"] == 1
        stale.refresh_from_db()
        assert stale.status == LoanStatus.EXPIRED
        assert UserBlock.objects.filter(user=org.lab_assistant_fis_1).exists()
        assert TransferRequest.objects.get().status == RequestStatus.EXPIRED

    def test_command(self, org, capsys):
        call_command("run_scheduled_tasks")
        assert "Rotinas executadas" in capsys.readouterr().out
