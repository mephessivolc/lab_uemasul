"""Leitura e validação da planilha de importação do inventário (seção 7.6).

Nada é gravado aqui: o resultado é mostrado para conferência e só depois
importado (services.import_equipment), tudo ou nada.
"""

import csv
import io
import unicodedata
import zipfile
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError

from .models import Equipment, EquipmentCategory, UnitOfMeasure
from .services import parse_quantity

COLUMNS = {
    "codigo": "code",
    "nome": "name",
    "categoria": "category",
    "unidade": "unit",
    "quantidade": "quantity",
    "descricao": "description",
    "conteudo_do_kit": "kit_contents",
    "patrimonio": "patrimony",
    "localizacao": "location",
    "estoque_minimo": "min_stock",
}
REQUIRED = ("code", "name", "category", "unit", "quantity")
TEMPLATE_HEADER = list(COLUMNS)
TEMPLATE_EXAMPLE = [
    "FIS-001",
    "Multímetro digital",
    "Durável",
    "un",
    "10",
    "Multímetro de bancada",
    "",
    "",
    "Armário 2",
    "",
]
MAX_ROWS = 2000


def _key(text) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return "_".join(text.strip().lower().replace("-", " ").split())


def _check_size(uploaded, name):
    """Recusa arquivos grandes e planilhas compactadas que "explodem" ao abrir."""
    if uploaded.size > settings.IMPORT_MAX_MB * 1024 * 1024:
        raise ValidationError(f"A planilha passa de {settings.IMPORT_MAX_MB} MB.")
    if name.endswith(".xlsx"):
        try:
            with zipfile.ZipFile(uploaded) as archive:
                total = sum(info.file_size for info in archive.infolist())
        except zipfile.BadZipFile as error:
            raise ValidationError("O arquivo .xlsx está corrompido.") from error
        finally:
            uploaded.seek(0)
        if total > settings.IMPORT_MAX_UNCOMPRESSED_MB * 1024 * 1024:
            raise ValidationError("A planilha é grande demais para ser importada.")


def read_rows(uploaded) -> list[dict]:
    """Lê CSV (separado por ; ou ,) ou XLSX e devolve dicionários por coluna."""
    name = (uploaded.name or "").lower()
    if name.endswith((".xlsx", ".csv")):
        _check_size(uploaded, name)
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook

        sheet = load_workbook(uploaded, read_only=True, data_only=True).active
        rows = [
            ["" if value is None else value for value in row]
            for row in sheet.iter_rows(values_only=True)
        ]
    elif name.endswith(".csv"):
        raw = uploaded.read()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        dialect = csv.Sniffer().sniff(text.splitlines()[0] if text else ";", delimiters=";,")
        rows = list(csv.reader(io.StringIO(text), dialect))
    else:
        raise ValidationError("Envie um arquivo .xlsx ou .csv.")

    rows = [row for row in rows if any(str(cell).strip() for cell in row)]
    if not rows:
        raise ValidationError("A planilha está vazia.")
    header = [_key(cell) for cell in rows[0]]
    missing = [col for col, field in COLUMNS.items() if field in REQUIRED and col not in header]
    if missing:
        raise ValidationError(f"Colunas obrigatórias ausentes: {', '.join(missing)}.")
    if len(rows) - 1 > MAX_ROWS:
        raise ValidationError(f"A planilha tem mais de {MAX_ROWS} linhas.")

    result = []
    for line, row in enumerate(rows[1:], start=2):
        values = dict(zip(header, row, strict=False))
        item = {field: str(values.get(col, "") or "").strip() for col, field in COLUMNS.items()}
        item["line"] = line
        result.append(item)
    return result


def _find_category(value):
    key = _key(value)
    for category in EquipmentCategory.objects.active():
        if _key(category.name) == key:
            return category
    return None


def _find_unit(value):
    key = _key(value)
    for unit in UnitOfMeasure.objects.active():
        if key in (_key(unit.symbol), _key(unit.name)):
            return unit
    return None


def validate_rows(rows) -> tuple[list[dict], list[str]]:
    """Valida as linhas. Retorna (linhas prontas, erros "Linha N: ...")."""
    errors, clean, seen = [], [], set()
    existing = {code.lower() for code in Equipment.objects.values_list("code", flat=True)}

    for item in rows:
        line = item["line"]
        problems = [
            f"campo {col} vazio" for col, f in COLUMNS.items() if f in REQUIRED and not item[f]
        ]
        category = _find_category(item["category"]) if item["category"] else None
        unit = _find_unit(item["unit"]) if item["unit"] else None
        if item["category"] and category is None:
            problems.append(f"categoria “{item['category']}” não existe")
        if item["unit"] and unit is None:
            problems.append(f"unidade “{item['unit']}” não existe")

        code = item["code"]
        if code and code.lower() in existing:
            problems.append(f"o código {code} já está cadastrado")
        if code and code.lower() in seen:
            problems.append(f"o código {code} aparece mais de uma vez na planilha")
        seen.add(code.lower())

        quantity = min_stock = None
        if item["quantity"]:
            try:
                quantity = parse_quantity(item["quantity"])
                if quantity < 0:
                    raise ValidationError("negativa")
            except ValidationError:
                problems.append("quantidade inválida")
        if item["min_stock"]:
            try:
                min_stock = parse_quantity(item["min_stock"])
            except ValidationError:
                problems.append("estoque mínimo inválido")

        if unit and quantity is not None and quantity > 0:
            decimals = max(0, -quantity.normalize().as_tuple().exponent)
            if decimals > unit.decimal_places:
                problems.append(f"a unidade {unit.symbol} não aceita {quantity}")
        if category and unit and category.behavior != "CONSUMABLE" and unit.allows_decimal:
            problems.append("duráveis e kits precisam de unidade inteira")

        if problems:
            errors.append(f"Linha {line}: " + "; ".join(problems) + ".")
            continue
        clean.append(
            {
                **item,
                "category": category,
                "unit": unit,
                "quantity": quantity or Decimal("0"),
                "min_stock": min_stock,
            }
        )
    return clean, errors


def to_session(rows) -> list[dict]:
    """Versão serializável das linhas validadas (guardada na sessão até confirmar)."""
    return [
        {
            **row,
            "category": row["category"].pk,
            "unit": row["unit"].pk,
            "quantity": str(row["quantity"]),
            "min_stock": None if row["min_stock"] is None else str(row["min_stock"]),
        }
        for row in rows
    ]


def from_session(rows) -> list[dict]:
    categories = {c.pk: c for c in EquipmentCategory.objects.all()}
    units = {u.pk: u for u in UnitOfMeasure.objects.all()}
    return [
        {
            **row,
            "category": categories[row["category"]],
            "unit": units[row["unit"]],
            "quantity": Decimal(row["quantity"]),
            "min_stock": None if row["min_stock"] is None else Decimal(row["min_stock"]),
        }
        for row in rows
    ]
