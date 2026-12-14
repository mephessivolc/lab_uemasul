"""Utilitários para montar cenários de empréstimo nos testes."""

import io
from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.inventory.tests.factories import EquipmentFactory, category, stock, unit
from apps.loans import services, terms
from apps.loans.models import UsageType


def equipment(org, lab=None, quantity=10, **kwargs):
    eq = EquipmentFactory(laboratory=lab or org.lab_fis_1, **kwargs)
    stock(eq, quantity, org.admin)
    return eq


def consumable(org, lab=None, quantity="2"):
    return equipment(org, lab, quantity, category=category("CONSUMABLE"), unit=unit("L"))


def kit(org, lab=None, quantity=4):
    return equipment(org, lab, quantity, category=category("KIT"))


def request(user, *pairs, days=7, **kwargs):
    return services.create_request(
        user,
        items=[(eq, Decimal(str(q))) for eq, q in pairs],
        usage_type=kwargs.pop("usage_type", UsageType.EXTERNAL),
        purpose=kwargs.pop("purpose", "Aula prática"),
        due_date=timezone.localdate() + timedelta(days=days),
        **kwargs,
    )


def signed_pdf(lab_loan, *, code=None, signed=True):
    """PDF gerado pelo sistema, com uma assinatura simulada acrescentada."""
    lab_loan.refresh_from_db()
    if code is not None:
        lab_loan.term_code = code  # termo "de outro pedido" (não é salvo)
    data = terms.build_pdf(lab_loan)
    if signed:
        data += b"\n% assinatura simulada: /Type /Sig /ByteRange [0 10 20 30]\n"
    return SimpleUploadedFile("termo-assinado.pdf", data, content_type="application/pdf")


def advance(org, lab_loan, until, *, confirm=True):
    """Leva um pedido até a etapa indicada, com os atores corretos."""
    steps = ["VERIFIED", "APPROVED", "READY", "CHECKED_OUT"]
    lab_loan.refresh_from_db()
    order = ["REQUESTED", *steps]
    for step in steps[order.index(lab_loan.status) :]:
        lab_loan.refresh_from_db()
        if step == "VERIFIED":
            services.verify(org.lab_assistant_fis_1, lab_loan)
        elif step == "APPROVED":
            services.approve(org.professor_fis_1, lab_loan)
        elif step == "READY":
            services.separate(org.lab_assistant_fis_1, lab_loan, confirm_registration=confirm)
        elif step == "CHECKED_OUT":
            services.upload_signed_term(lab_loan.request.requester, lab_loan, signed_pdf(lab_loan))
            services.check_out(org.lab_assistant_fis_1, lab_loan)
        if step == until:
            break
    lab_loan.refresh_from_db()
    return lab_loan


def age(lab_loan, **delta):
    type(lab_loan).objects.filter(pk=lab_loan.pk).update(
        stage_started_at=timezone.now() - timedelta(**delta)
    )
    lab_loan.refresh_from_db()


__all__ = ["io", "advance", "age", "consumable", "equipment", "kit", "request", "signed_pdf"]
