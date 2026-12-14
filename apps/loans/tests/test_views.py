import io

import pytest
from django.urls import reverse
from pypdf import PdfReader

from apps.loans.models import LabLoan, LoanStatus, UserBlock

from .helpers import advance, equipment, request, signed_pdf

pytestmark = pytest.mark.django_db


def data(**overrides):
    from datetime import timedelta

    from django.utils import timezone

    values = {
        "action": "submit",
        "usage_type": "CLASSROOM",
        "purpose": "Aula de Óptica",
        "due_date": (timezone.localdate() + timedelta(days=5)).isoformat(),
        "longer_period_note": "",
    }
    values.update(overrides)
    return values


class TestCartAndRequest:
    def test_add_to_cart_and_submit(self, client, org):
        a = equipment(org, org.lab_fis_1)
        b = equipment(org, org.lab_qui)
        client.force_login(org.common)
        client.post(reverse("loans:cart_add", args=[a.pk]), {"quantity": "2"})
        client.post(reverse("loans:cart_add", args=[b.pk]), {"quantity": "1"})
        content = client.get(reverse("loans:cart")).content.decode()
        assert a.name in content and b.name in content

        response = client.post(reverse("loans:cart"), data())
        assert response.url == reverse("loans:my_loans")
        assert LabLoan.objects.filter(request__requester=org.common).count() == 2
        assert "🧺 0" in client.get(reverse("core:home")).content.decode()

    def test_invalid_quantity_message(self, client, org):
        a = equipment(org)
        client.force_login(org.common)
        client.post(reverse("loans:cart_add", args=[a.pk]), {"quantity": "1,5"}, follow=True)
        assert client.session.get("loan_cart", {}) == {}

    def test_update_and_remove(self, client, org):
        a = equipment(org)
        client.force_login(org.common)
        client.post(reverse("loans:cart_add", args=[a.pk]), {"quantity": "2"})
        client.post(reverse("loans:cart"), {"action": "update", f"qty_{a.pk}": "3"})
        assert client.session["loan_cart"][str(a.pk)] == "3"
        client.post(reverse("loans:cart"), {"action": f"remove_{a.pk}"})
        assert client.session["loan_cart"] == {}

    def test_blocked_user_sees_notice(self, client, org):
        a = equipment(org)
        loan = advance(org, request(org.common, (a, 1)).lab_loans.get(), "CHECKED_OUT")
        from apps.loans import services

        services.register_return(
            org.lab_assistant_fis_1,
            loan,
            results={loan.items.get().pk: {"missing": 1}},
            occurrence_description="Perdido",
        )
        client.force_login(org.common)
        assert "impedido" in client.get(reverse("loans:cart")).content.decode()
        assert "impedido" in client.get(reverse("loans:my_loans")).content.decode()


class TestWorkflowThroughViews:
    def test_full_cycle(self, client, org):
        a = equipment(org)
        loan = request(org.common, (a, 2)).lab_loans.get()

        client.force_login(org.lab_assistant_fis_1)
        assert (
            "Confirmar disponibilidade"
            in client.get(reverse("loans:detail", args=[loan.pk])).content.decode()
        )
        client.post(reverse("loans:verify", args=[loan.pk]))

        client.force_login(org.professor_fis_1)
        item = loan.items.get()
        client.post(
            reverse("loans:approve", args=[loan.pk]),
            {
                f"qty_{item.pk}": "1",
                "due_date": loan.due_date.isoformat(),
                "justification": "Turma menor",
            },
        )
        loan.refresh_from_db()
        assert loan.status == LoanStatus.APPROVED

        client.force_login(org.lab_assistant_fis_1)
        response = client.post(reverse("loans:separate", args=[loan.pk]), follow=True)
        assert "não foi confirmado" in response.content.decode()  # requerente pendente
        client.post(reverse("loans:separate", args=[loan.pk]), {"confirm_registration": "on"})

        client.force_login(org.common)
        pdf = client.get(reverse("loans:term_pdf", args=[loan.pk]))
        assert pdf["Content-Type"] == "application/pdf"
        client.post(reverse("loans:term_upload", args=[loan.pk]), {"file": signed_pdf(loan)})

        client.force_login(org.lab_assistant_fis_1)
        client.post(reverse("loans:checkout", args=[loan.pk]))
        client.post(
            reverse("loans:return", args=[loan.pk]),
            {
                f"damaged_{item.pk}": "0",
                f"missing_{item.pk}": "0",
                f"note_{item.pk}": "",
                "occurrence_description": "",
            },
        )
        loan.refresh_from_db()
        assert loan.status == LoanStatus.RETURNED

    def test_errors_are_shown(self, client, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "READY")
        client.force_login(org.lab_assistant_fis_1)
        response = client.post(reverse("loans:checkout", args=[loan.pk]), follow=True)
        assert "termo assinado" in response.content.decode()

    def test_return_with_occurrence_through_view(self, client, org):
        loan = advance(org, request(org.common, (equipment(org), 2)).lab_loans.get(), "CHECKED_OUT")
        item = loan.items.get()
        client.force_login(org.lab_assistant_fis_1)
        client.post(
            reverse("loans:return", args=[loan.pk]),
            {
                f"damaged_{item.pk}": "1",
                f"missing_{item.pk}": "0",
                f"note_{item.pk}": "tela",
                "occurrence_description": "Tela trincada",
            },
        )
        assert UserBlock.objects.filter(user=org.common).exists()

        client.force_login(org.professor_fis_1)
        content = client.get(reverse("loans:blocks")).content.decode()
        assert "Tela trincada" in content
        block = UserBlock.objects.get()
        client.post(
            reverse("loans:release_block", args=[block.pk]), {"memo": "Consertado pelo aluno"}
        )
        block.refresh_from_db()
        assert block.released_at


class TestAccess:
    def test_other_users_cannot_see_the_loan(self, client, org):
        loan = request(org.common, (equipment(org), 1)).lab_loans.get()
        for user in (org.professor_b, org.course_assistant_physics):
            client.force_login(user)
            assert client.get(reverse("loans:detail", args=[loan.pk])).status_code == 403

    def test_requester_and_lab_staff_can(self, client, org):
        loan = request(org.common, (equipment(org), 1)).lab_loans.get()
        for user in (
            org.common,
            org.lab_assistant_fis_1,
            org.professor_fis_1,
            org.course_director_physics,
        ):
            client.force_login(user)
            assert client.get(reverse("loans:detail", args=[loan.pk])).status_code == 200

    def test_lab_queue_only_for_staff(self, client, org):
        request(org.common, (equipment(org), 1))
        client.force_login(org.common)
        assert client.get(reverse("loans:lab_queue")).status_code == 403
        client.force_login(org.lab_assistant_fis_1)
        response = client.get(reverse("loans:lab_queue"))
        assert org.common.full_name in response.content.decode()

    def test_queue_shows_only_own_labs(self, client, org):
        request(org.common, (equipment(org, org.lab_b), 1))
        client.force_login(org.lab_assistant_fis_1)
        assert org.common.full_name not in client.get(reverse("loans:lab_queue")).content.decode()

    def test_signed_term_is_private(self, client, org):
        loan = advance(org, request(org.common, (equipment(org), 1)).lab_loans.get(), "CHECKED_OUT")
        signed = loan.signed_terms.get()
        client.force_login(org.professor_b)
        assert client.get(reverse("loans:signed_term", args=[signed.pk])).status_code == 403
        client.force_login(org.lab_assistant_fis_1)
        response = client.get(reverse("loans:signed_term", args=[signed.pk]))
        assert response.status_code == 200
        assert b"".join(response.streaming_content).startswith(b"%PDF")


def test_term_pdf_content(client, org):
    a = equipment(org, name="Multímetro digital")
    loan = advance(org, request(org.common, (a, 2)).lab_loans.get(), "APPROVED")
    client.force_login(org.common)
    response = client.get(reverse("loans:term_pdf", args=[loan.pk]))
    text = " ".join(page.extract_text() for page in PdfReader(io.BytesIO(response.content)).pages)
    assert loan.term_code in text
    assert "Multímetro digital" in text
    assert org.lab_fis_1.name in text
    assert org.common.full_name in text


@pytest.mark.parametrize("model", ["labloan", "occurrence", "userblock"])
def test_admin_pages(client, org, model):
    client.force_login(org.admin)
    assert client.get(reverse(f"admin:loans_{model}_changelist")).status_code == 200
