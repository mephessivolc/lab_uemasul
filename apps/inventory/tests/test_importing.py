import io

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook

from apps.inventory import importing, services
from apps.inventory.models import Equipment

from .factories import EquipmentFactory

pytestmark = pytest.mark.django_db

HEADER = "codigo;nome;categoria;unidade;quantidade;descricao;localizacao;estoque_minimo\n"


def csv_file(body, header=HEADER, encoding="utf-8-sig"):
    return SimpleUploadedFile("inventario.csv", (header + body).encode(encoding))


def test_reads_csv_with_semicolon_and_accents():
    rows = importing.read_rows(csv_file("FIS-1;Multímetro;Durável;un;10;Digital;Armário 2;\n"))
    assert rows[0]["name"] == "Multímetro" and rows[0]["line"] == 2


def test_reads_latin1_csv_with_comma():
    header = HEADER.replace(";", ",")
    rows = importing.read_rows(csv_file("FIS-1,Béquer,Durável,un,5,,,\n", header, "latin-1"))
    assert rows[0]["name"] == "Béquer"


def test_reads_xlsx():
    book = Workbook()
    sheet = book.active
    sheet.append(["Código", "Nome", "Categoria", "Unidade", "Quantidade"])
    sheet.append(["QUI-1", "Álcool 70%", "Consumível", "L", 2.5])
    buffer = io.BytesIO()
    book.save(buffer)
    rows = importing.read_rows(SimpleUploadedFile("inv.xlsx", buffer.getvalue()))
    clean, errors = importing.validate_rows(rows)
    assert errors == []
    assert str(clean[0]["quantity"]) == "2.5"


def test_missing_required_column():
    with pytest.raises(ValidationError, match="quantidade"):
        importing.read_rows(csv_file("", header="codigo;nome;categoria;unidade\n"))


def test_rejects_other_formats():
    with pytest.raises(ValidationError, match=".xlsx ou .csv"):
        importing.read_rows(SimpleUploadedFile("inv.pdf", b"x"))


def test_validation_reports_every_problem_by_line(org):
    EquipmentFactory(code="FIS-9", laboratory=org.lab_fis_1)
    body = (
        "FIS-1;Multímetro;Durável;un;10;;;\n"
        "FIS-1;Repetido;Durável;un;1;;;\n"
        "FIS-9;Existente;Durável;un;1;;;\n"
        "FIS-2;Fonte;Inexistente;un;1;;;\n"
        "FIS-3;Cabo;Durável;un;1,5;;;\n"
        "FIS-4;Fio;Durável;m;2;;;\n"
        ";Sem código;Durável;un;1;;;\n"
    )
    clean, errors = importing.validate_rows(importing.read_rows(csv_file(body)))
    assert len(clean) == 1
    text = " ".join(errors)
    assert "Linha 3" in text and "mais de uma vez" in text
    assert "Linha 4" in text and "já está cadastrado" in text
    assert "Linha 5" in text and "categoria" in text
    assert "Linha 6" in text and "não aceita" in text
    assert "Linha 7" in text and "unidade inteira" in text
    assert "Linha 8" in text and "codigo vazio" in text


def test_import_creates_all_with_entries(org):
    body = "FIS-1;Multímetro;Durável;un;10;;Armário 2;\nQUI-1;Álcool;Consumível;L;2,5;;;1\n"
    clean, errors = importing.validate_rows(importing.read_rows(csv_file(body)))
    assert not errors
    services.import_equipment(org.professor_fis_1, org.lab_fis_1, clean)
    multimeter = Equipment.objects.get(code="FIS-1")
    assert multimeter.balances()["total"] == 10 and multimeter.location == "Armário 2"
    assert str(Equipment.objects.get(code="QUI-1").min_stock) == "1.000"


def test_only_professor_or_admin_imports(org):
    with pytest.raises(PermissionDenied):
        services.import_equipment(org.lab_assistant_fis_1, org.lab_fis_1, [])
