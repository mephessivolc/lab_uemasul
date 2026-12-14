"""Termo de responsabilidade em PDF (seção 8.4).

Um termo por pedido de laboratório, gerado após a aprovação. O requerente
assina (ex.: assinatura eletrônica gov.br) e envia o PDF. O sistema confere
que é um PDF assinado e que contém o código do termo; a validade da
assinatura é conferida pela equipe no validador oficial.
"""

import io
import re
import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from fpdf import FPDF

from apps.inventory.templatetags.inventory_tags import qty

from .models import LabLoan, UsageType

SIGNATURE_PATTERN = re.compile(rb"/Type\s*/Sig\b")
BYTE_RANGE_PATTERN = re.compile(rb"/ByteRange\s*\[")


def new_term_code(lab_loan) -> str:
    return f"T{lab_loan.pk:06d}-{secrets.token_hex(3).upper()}"


def _text(value) -> str:
    """As fontes padrão do PDF usam Latin-1: troca caracteres fora dela."""
    return (
        str(value)
        .replace("—", "-")
        .replace("–", "-")
        .encode("latin-1", "replace")
        .decode("latin-1")
    )


def build_pdf(lab_loan: LabLoan) -> bytes:
    request = lab_loan.request
    user = request.requester
    lab = lab_loan.laboratory

    pdf = FPDF(format="A4")
    pdf.set_title(f"Termo de responsabilidade {lab_loan.term_code}")
    pdf.set_subject(lab_loan.term_code)
    pdf.set_keywords(f"termo {lab_loan.term_code}")
    pdf.set_author(settings.SITE_NAME)
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, _text("TERMO DE RESPONSABILIDADE - EMPRÉSTIMO DE EQUIPAMENTOS"), align="C")
    pdf.ln(8)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, _text(settings.SITE_NAME), align="C")
    pdf.ln(10)

    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, _text(f"Código do termo: {lab_loan.term_code}"))
    pdf.ln(8)

    pdf.set_font("Helvetica", "", 10)
    rows = [
        ("Laboratório", f"{lab} ({lab.course} - {lab.course.center})"),
        ("Requerente", user.full_name),
        ("CPF", user.cpf_formatted),
        ("E-mail", user.email),
        ("Tipo de uso", UsageType(request.usage_type).label),
        ("Finalidade", request.purpose),
        ("Data de devolução", lab_loan.due_date.strftime("%d/%m/%Y")),
    ]
    for label, value in rows:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(40, 6, _text(f"{label}:"))
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 6, _text(value), new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_fill_color(230, 230, 230)
    pdf.cell(35, 7, _text("Código"), border=1, fill=True)
    pdf.cell(110, 7, _text("Equipamento"), border=1, fill=True)
    pdf.cell(35, 7, _text("Quantidade"), border=1, fill=True, align="R")
    pdf.ln()
    pdf.set_font("Helvetica", "", 9)
    for item in lab_loan.items.select_related("equipment__unit").filter(approved_quantity__gt=0):
        equipment = item.equipment
        description = equipment.name
        if equipment.is_kit and equipment.kit_contents:
            description += f" (kit: {equipment.kit_contents.splitlines()[0]})"
        pdf.cell(35, 6, _text(equipment.code), border=1)
        pdf.cell(110, 6, _text(description[:70]), border=1)
        amount = f"{qty(item.approved_quantity, equipment.unit)} {equipment.unit.symbol}"
        pdf.cell(35, 6, _text(amount), border=1, align="R")
        pdf.ln()

    pdf.ln(6)
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(0, 6, _text(settings.LOAN_TERM_TEXT), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    pdf.cell(0, 6, _text(f"Gerado em {timezone.localtime():%d/%m/%Y %H:%M}."))
    pdf.ln(16)
    pdf.cell(0, 6, "_" * 60, align="C")
    pdf.ln(6)
    pdf.cell(0, 6, _text(f"{user.full_name} - assinatura digital (ex.: gov.br)"), align="C")

    buffer = io.BytesIO()
    pdf.output(buffer)
    return buffer.getvalue()


def validate_signed_pdf(uploaded, lab_loan: LabLoan) -> bytes:
    """Confere o arquivo enviado. Retorna o conteúdo, ou levanta ValidationError."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    max_bytes = settings.LOAN_TERM_MAX_MB * 1024 * 1024
    if uploaded.size > max_bytes:
        raise ValidationError(f"O arquivo passa de {settings.LOAN_TERM_MAX_MB} MB.")
    data = uploaded.read()
    if not data.startswith(b"%PDF"):
        raise ValidationError("Envie o termo em PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        text = " ".join(page.extract_text() or "" for page in reader.pages)
        metadata = " ".join(str(value) for value in (reader.metadata or {}).values())
    except (PdfReadError, ValueError, KeyError) as error:
        raise ValidationError("Não foi possível ler o PDF enviado.") from error

    code = lab_loan.term_code or ""
    if code not in text and code not in metadata:
        raise ValidationError(
            "Este PDF não é o termo deste pedido (código não encontrado). "
            "Baixe o termo do pedido, assine e envie o arquivo assinado."
        )
    if not (SIGNATURE_PATTERN.search(data) and BYTE_RANGE_PATTERN.search(data)):
        raise ValidationError(
            "O PDF não tem assinatura digital. Assine o termo (ex.: pelo gov.br) e envie de novo."
        )
    return data
