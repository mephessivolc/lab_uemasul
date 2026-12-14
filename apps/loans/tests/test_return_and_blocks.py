from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from apps.core import events
from apps.loans import policies, services
from apps.loans.models import BlockOrigin, LabLoan, LoanStatus, UserBlock

from .helpers import advance, age, equipment, kit, request

pytestmark = pytest.mark.django_db


def checked_out(org, *pairs, user=None):
    loan = request(user or org.common, *pairs).lab_loans.get()
    return advance(org, loan, "CHECKED_OUT")


class TestReturn:
    def test_damage_missing_and_kit_generate_occurrence_and_block(self, org):
        scope, kits = equipment(org), kit(org)
        loan = checked_out(org, (scope, 3), (kits, 2))
        items = {item.equipment_id: item.pk for item in loan.items.all()}
        with pytest.raises(ValidationError, match="Descreva a ocorrência"):
            services.register_return(
                org.lab_assistant_fis_1, loan, results={items[scope.pk]: {"damaged": 1}}
            )
        services.register_return(
            org.lab_assistant_fis_1,
            loan,
            results={
                items[scope.pk]: {"damaged": 1, "missing": 1},
                items[kits.pk]: {"incomplete": 1, "note": "faltam 2 LEDs"},
            },
            occurrence_description="Um osciloscópio com tela quebrada e outro não devolvido.",
        )
        balances = scope.balances()
        assert (balances["total"], balances["damaged"], balances["loaned"]) == (9, 1, 0)
        assert kits.balances()["incomplete"] == 1
        block = UserBlock.objects.get(user=org.common)
        assert block.origin == BlockOrigin.OCCURRENCE and block.occurrence
        assert policies.is_blocked(org.common)

    def test_quantities_must_fit(self, org):
        a = equipment(org)
        loan = checked_out(org, (a, 2))
        item = loan.items.get()
        with pytest.raises(ValidationError, match="passam do emprestado"):
            services.register_return(
                org.lab_assistant_fis_1,
                loan,
                results={item.pk: {"damaged": 2, "missing": 1}},
                occurrence_description="x",
            )

    def test_clean_return_does_not_block(self, org):
        loan = checked_out(org, (equipment(org), 1))
        services.register_return(org.lab_assistant_fis_1, loan)
        assert not policies.is_blocked(org.common)


class TestBlocks:
    def test_block_cancels_open_requests_and_releases_stock(self, org):
        a = equipment(org)
        loan = checked_out(org, (a, 1))
        pending = advance(org, request(org.common, (a, 2)).lab_loans.get(), "VERIFIED")
        with events.capture() as captured:
            services.register_return(
                org.lab_assistant_fis_1,
                loan,
                results={loan.items.get().pk: {"damaged": 1}},
                occurrence_description="Quebrado",
            )
        pending.refresh_from_db()
        assert pending.status == LoanStatus.CANCELED
        assert "bloqueado" in pending.transitions.last().justification
        assert a.balances()["committed"] == 0
        names = [name for name, _ in captured]
        assert "user.blocked" in names and "loan.canceled" in names

    def test_blocked_user_cannot_request(self, org):
        a = equipment(org)
        loan = checked_out(org, (a, 1))
        services.register_return(
            org.lab_assistant_fis_1,
            loan,
            results={loan.items.get().pk: {"missing": 1}},
            occurrence_description="Perdido",
        )
        with pytest.raises(PermissionDenied, match="impedido"):
            request(org.common, (a, 1))

    def test_release_requires_memo_and_professor(self, org):
        a = equipment(org)
        loan = checked_out(org, (a, 1))
        services.register_return(
            org.lab_assistant_fis_1,
            loan,
            results={loan.items.get().pk: {"damaged": 1}},
            occurrence_description="Quebrado",
        )
        block = UserBlock.objects.get()
        with pytest.raises(PermissionDenied):
            services.release_block(org.lab_assistant_fis_1, block, memo="ok")
        with pytest.raises(ValidationError, match="memorando"):
            services.release_block(org.professor_fis_1, block, memo="")
        services.release_block(org.professor_fis_1, block, memo="Ressarciu o equipamento.")
        assert not policies.is_blocked(org.common)
        block.refresh_from_db()
        assert block.released_by == org.professor_fis_1

    def test_overdue_blocks_immediately_and_releases_on_return(self, org):
        a = equipment(org)
        loan = checked_out(org, (a, 1))
        LabLoan.objects.filter(pk=loan.pk).update(due_date=timezone.localdate() - timedelta(days=1))
        assert policies.is_blocked(org.common)  # mesmo antes da rotina automática

        other = advance(org, request(org.lab_assistant_fis_1, (a, 1)).lab_loans.get(), "VERIFIED")
        assert services.register_overdue_blocks() == 1
        assert services.register_overdue_blocks() == 0  # não duplica
        block = UserBlock.objects.get(user=org.common, origin=BlockOrigin.OVERDUE)
        other.refresh_from_db()
        assert other.status == LoanStatus.VERIFIED  # pedidos de outras pessoas não mudam

        services.register_return(org.lab_assistant_fis_1, loan)
        block.refresh_from_db()
        assert block.released_at and "devolução" in block.release_memo
        assert not policies.is_blocked(org.common)

    def test_overdue_block_is_not_released_by_hand(self, org):
        loan = checked_out(org, (equipment(org), 1))
        LabLoan.objects.filter(pk=loan.pk).update(due_date=timezone.localdate() - timedelta(days=1))
        services.register_overdue_blocks()
        with pytest.raises(ValidationError, match="automaticamente"):
            services.release_block(org.professor_fis_1, UserBlock.objects.get(), memo="x")


class TestExpiration:
    def test_analysis_expires_after_120h(self, org):
        a = equipment(org)
        requested = request(org.common, (a, 1)).lab_loans.get()
        verified = advance(
            org, request(org.lab_assistant_fis_1, (a, 2)).lab_loans.get(), "VERIFIED"
        )
        age(requested, hours=119)
        age(verified, hours=121)
        assert services.expire_stale() == 1
        verified.refresh_from_db()
        assert verified.status == LoanStatus.EXPIRED
        assert verified.transitions.last().actor is None
        assert a.balances()["committed"] == 0

    def test_not_picked_up_expires(self, org):
        a = equipment(org)
        loan = advance(org, request(org.common, (a, 1)).lab_loans.get(), "READY")
        age(loan, days=6)
        services.expire_stale()
        loan.refresh_from_db()
        assert loan.status == LoanStatus.EXPIRED
        assert "não retirado" in loan.transitions.last().justification
        assert a.balances()["available"] == 10
