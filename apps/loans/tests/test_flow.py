from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from apps.core import events
from apps.loans import services
from apps.loans.models import LabLoan, LoanStatus

from .helpers import advance, consumable, equipment, kit, request, signed_pdf

pytestmark = pytest.mark.django_db
D = Decimal


class TestRequest:
    def test_one_lab_loan_per_laboratory(self, org):
        a = equipment(org, org.lab_fis_1)
        b = equipment(org, org.lab_qui)
        loan_request = request(org.common, (a, 2), (b, 1))
        loans = loan_request.lab_loans.all()
        assert {loan.laboratory for loan in loans} == {org.lab_fis_1, org.lab_qui}
        assert all(loan.status == LoanStatus.REQUESTED for loan in loans)

    def test_same_equipment_twice_is_summed(self, org):
        a = equipment(org)
        loan = request(org.common, (a, 2), (a, 1)).lab_loans.get()
        assert loan.items.get().requested_quantity == 3

    def test_request_does_not_touch_stock(self, org):
        a = equipment(org)
        request(org.common, (a, 3))
        assert a.balances()["available"] == 10

    def test_due_date_limited_to_max(self, org):
        a = equipment(org)
        with pytest.raises(ValidationError, match="prazo máximo"):
            request(org.common, (a, 1), days=31)

    def test_unconfirmed_user_can_request(self, org):
        org.common.is_confirmed = False
        org.common.save()
        request(org.common, (equipment(org), 1))

    def test_publishes_event(self, org):
        with events.capture() as captured:
            request(org.common, (equipment(org), 1))
        assert [name for name, _ in captured] == ["loan.requested"]


class TestHappyPath:
    def test_full_cycle_and_stock(self, org):
        a = equipment(org)
        loan = request(org.common, (a, 3)).lab_loans.get()

        advance(org, loan, "VERIFIED")
        assert a.balances()["committed"] == 3 and a.balances()["available"] == 7
        a.refresh_from_db()
        assert a.last_verified_at is not None

        advance(org, loan, "APPROVED")
        assert loan.term_code

        advance(org, loan, "READY")
        advance(org, loan, "CHECKED_OUT")
        balances = a.balances()
        assert (balances["loaned"], balances["committed"]) == (3, 0)

        services.register_return(org.lab_assistant_fis_1, loan)
        loan.refresh_from_db()
        assert loan.status == LoanStatus.RETURNED and loan.returned_at
        assert a.balances()["available"] == 10
        steps = list(loan.transitions.values_list("to_status", flat=True))
        assert steps == ["REQUESTED", "VERIFIED", "APPROVED", "READY", "CHECKED_OUT", "RETURNED"]

    def test_consumable_leaves_stock_on_checkout(self, org):
        alcohol = consumable(org)
        loan = request(org.common, (alcohol, "0.5")).lab_loans.get()
        advance(org, loan, "CHECKED_OUT")
        balances = alcohol.balances()
        assert balances["total"] == D("1.5") and balances["loaned"] == 0
        services.register_return(org.lab_assistant_fis_1, loan)

    def test_professor_can_do_assistant_steps(self, org):
        loan = request(org.common, (equipment(org), 1)).lab_loans.get()
        services.verify(org.professor_fis_1, loan)


class TestVerification:
    def test_insufficient_stock(self, org):
        a = equipment(org, quantity=2)
        loan = request(org.common, (a, 5)).lab_loans.get()
        with pytest.raises(ValidationError, match="insuficiente"):
            services.verify(org.lab_assistant_fis_1, loan)

    def test_only_lab_staff(self, org):
        loan = request(org.common, (equipment(org), 1)).lab_loans.get()
        for user in (org.common, org.course_assistant_physics, org.professor_b):
            with pytest.raises(PermissionDenied):
                services.verify(user, loan)

    def test_first_to_act_takes_the_step(self, org):
        loan = request(org.common, (equipment(org), 1)).lab_loans.get()
        services.verify(org.lab_assistant_fis_1, loan)
        with pytest.raises(ValidationError, match="Ação indisponível"):
            services.verify(org.professor_fis_1, loan)


class TestApproval:
    def test_partial_approval_requires_justification_and_releases(self, org):
        a = equipment(org)
        loan = advance(org, request(org.common, (a, 4)).lab_loans.get(), "VERIFIED")
        item = loan.items.get()
        with pytest.raises(ValidationError, match="Justifique"):
            services.approve(org.professor_fis_1, loan, quantities={item.pk: 2})
        services.approve(
            org.professor_fis_1, loan, quantities={item.pk: 2}, justification="Turma menor"
        )
        assert a.balances()["committed"] == 2
        item.refresh_from_db()
        assert item.approved_quantity == 2

    def test_professor_can_extend_due_date(self, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "VERIFIED")
        longer = timezone.localdate() + timedelta(days=60)
        services.approve(org.professor_fis_1, loan, due_date=longer, justification="Projeto")
        loan.refresh_from_db()
        assert loan.due_date == longer

    def test_approving_nothing_is_rejected(self, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "VERIFIED")
        item = loan.items.get()
        with pytest.raises(ValidationError, match="Reprovar"):
            services.approve(org.professor_fis_1, loan, quantities={item.pk: 0}, justification="x")

    def test_assistant_cannot_approve(self, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "VERIFIED")
        with pytest.raises(PermissionDenied):
            services.approve(org.lab_assistant_fis_1, loan)

    def test_course_director_after_72h(self, org):
        from .helpers import age

        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "VERIFIED")
        with pytest.raises(PermissionDenied):
            services.approve(org.course_director_physics, loan)
        age(loan, hours=73)
        services.approve(org.course_director_physics, loan)

    def test_self_approval_respects_steps(self, org):
        # O professor pode aprovar o próprio pedido, mas o bolsista verifica.
        loan = request(org.professor_fis_1, (equipment(org), 1)).lab_loans.get()
        with pytest.raises(ValidationError):
            services.approve(org.professor_fis_1, loan)
        services.verify(org.lab_assistant_fis_1, loan)
        services.approve(org.professor_fis_1, loan)


class TestRejection:
    @pytest.mark.parametrize("stage", ["REQUESTED", "VERIFIED", "APPROVED"])
    def test_reject_releases_stock(self, org, stage):
        a = equipment(org)
        loan = request(org.common, (a, 3)).lab_loans.get()
        if stage != "REQUESTED":
            advance(org, loan, stage)
        actor = org.lab_assistant_fis_1 if stage != "VERIFIED" else org.professor_fis_1
        with events.capture() as captured:
            services.reject(actor, loan, reason="Equipamento em manutenção")
        loan.refresh_from_db()
        assert loan.status == LoanStatus.REJECTED
        assert a.balances()["available"] == 10
        assert captured[0][0] == "loan.rejected"
        assert captured[0][1]["reason"] == "Equipamento em manutenção"

    def test_reason_required(self, org):
        loan = request(org.common, (equipment(org), 1)).lab_loans.get()
        with pytest.raises(ValidationError, match="motivo"):
            services.reject(org.lab_assistant_fis_1, loan, reason=" ")

    def test_assistant_cannot_reject_during_approval(self, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "VERIFIED")
        with pytest.raises(PermissionDenied):
            services.reject(org.lab_assistant_fis_1, loan, reason="x")


class TestSeparationAndTerm:
    def test_unconfirmed_requester_blocks_separation(self, org):
        org.common.is_confirmed = False
        org.common.save()
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "APPROVED")
        with pytest.raises(ValidationError, match="não foi confirmado"):
            services.separate(org.lab_assistant_fis_1, loan)
        services.separate(org.lab_assistant_fis_1, loan, confirm_registration=True)
        org.common.refresh_from_db()
        assert org.common.is_confirmed and org.common.confirmed_by == org.lab_assistant_fis_1

    def test_checkout_requires_signed_term(self, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "READY")
        with pytest.raises(ValidationError, match="termo assinado"):
            services.check_out(org.lab_assistant_fis_1, loan)

    def test_term_can_be_sent_right_after_approval(self, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "APPROVED")
        services.upload_signed_term(org.common, loan, signed_pdf(loan))
        assert loan.signed_terms.count() == 1

    @pytest.mark.parametrize(
        ("kwargs", "message"),
        [({"code": "T999999-XXXXXX"}, "código não encontrado"), ({"signed": False}, "assinatura")],
    )
    def test_invalid_terms_are_refused(self, org, kwargs, message):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "READY")
        with pytest.raises(ValidationError, match=message):
            services.upload_signed_term(org.common, loan, signed_pdf(loan, **kwargs))

    def test_term_of_another_lab_is_refused(self, org):
        a, b = equipment(org, org.lab_fis_1), equipment(org, org.lab_fis_1)
        first = advance(org, request(org.common, (a, 1)).lab_loans.get(), "READY")
        second = advance(org, request(org.common, (b, 1)).lab_loans.get(), "READY")
        with pytest.raises(ValidationError, match="código"):
            services.upload_signed_term(org.common, second, signed_pdf(first))

    def test_only_requester_uploads(self, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "READY")
        with pytest.raises(PermissionDenied):
            services.upload_signed_term(org.lab_assistant_fis_1, loan, signed_pdf(loan))

    def test_resending_keeps_all_versions(self, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "READY")
        services.upload_signed_term(org.common, loan, signed_pdf(loan))
        services.upload_signed_term(org.common, loan, signed_pdf(loan))
        assert loan.signed_terms.count() == 2


class TestWithdraw:
    def test_requester_withdraws_until_pickup(self, org):
        a = equipment(org)
        loan = advance(org, request(org.common, (a, 2)).lab_loans.get(), "READY")
        services.withdraw(org.common, loan)
        loan.refresh_from_db()
        assert loan.status == LoanStatus.CANCELED
        assert a.balances()["available"] == 10

    def test_not_after_pickup_nor_by_others(self, org):
        loan = request(org.common, (equipment(org), 1)).lab_loans.get()
        with pytest.raises(PermissionDenied):
            services.withdraw(org.professor_fis_1, loan)
        advance(org, loan, "CHECKED_OUT")
        with pytest.raises(PermissionDenied):
            services.withdraw(org.common, loan)


def test_labs_are_independent(org):
    a = equipment(org, org.lab_fis_1)
    b = equipment(org, org.lab_qui)
    loans = {loan.laboratory: loan for loan in request(org.common, (a, 1), (b, 1)).lab_loans.all()}
    services.verify(org.lab_assistant_fis_1, loans[org.lab_fis_1])
    services.reject(org.center_director_a, loans[org.lab_qui], reason="Sem professor no momento")
    statuses = dict(LabLoan.objects.values_list("laboratory", "status"))
    assert statuses == {org.lab_fis_1.pk: LoanStatus.VERIFIED, org.lab_qui.pk: LoanStatus.REJECTED}


def test_kit_helper_available(org):
    assert kit(org).is_kit
