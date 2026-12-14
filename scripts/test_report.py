"""Relatório dos testes automatizados para documentos (ex.: pedido de registro).

Lê o resultado dos testes (JUnit XML) e, se existir, o relatório de cobertura,
e gera uma tabela em português por módulo do sistema.

Uso (na máquina, com Python 3, depois de gerar os relatórios):

    python3 scripts/test_report.py
    python3 scripts/test_report.py --pasta relatorios --codigo codigo-fonte.zip

Saída: relatorios/relatorio-testes.md (e o mesmo conteúdo no terminal).
"""

import argparse
import hashlib
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

MODULES = OrderedDict(
    [
        ("accounts", "Usuários e autenticação"),
        ("organization", "Organização e permissões"),
        ("inventory", "Inventário"),
        ("loans", "Empréstimos"),
        ("notifications", "Notificações e rotinas automáticas"),
        ("audit", "Auditoria"),
        ("core", "Núcleo, segurança e desempenho"),
    ]
)
COVERAGE_LINE = re.compile(r"^(\S+)\s+(\d+)\s+(\d+)(?:\s+\d+\s+\d+)?\s+([\d.]+)%")


def module_of(path_or_class: str) -> str:
    """'apps.loans.tests.test_flow.X' ou 'apps/loans/models.py' → 'loans'."""
    parts = re.split(r"[./\\]", path_or_class)
    if len(parts) > 1 and parts[0] == "apps":
        return parts[1]
    return "outros"


def label(module: str) -> str:
    return MODULES.get(module, "Outros")


def read_tests(xml_path: Path):
    stats = OrderedDict((module, _empty()) for module in MODULES)
    root = ET.parse(xml_path).getroot()
    timestamp = None
    for suite in root.iter("testsuite"):
        timestamp = timestamp or suite.get("timestamp")
        for case in suite.iter("testcase"):
            module = module_of(case.get("classname", ""))
            item = stats.setdefault(module, _empty())
            item["total"] += 1
            item["time"] += float(case.get("time") or 0)
            if case.find("failure") is not None:
                item["failed"] += 1
            elif case.find("error") is not None:
                item["errors"] += 1
            elif case.find("skipped") is not None:
                item["skipped"] += 1
            else:
                item["passed"] += 1
    return {k: v for k, v in stats.items() if v["total"]}, timestamp


def _empty():
    return {"total": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0, "time": 0.0}


def read_coverage(txt_path: Path):
    """Cobertura total e por módulo (somando linhas executáveis e não cobertas)."""
    if not txt_path.exists():
        return None, {}
    per_module, total = {}, None
    for line in txt_path.read_text(encoding="utf-8").splitlines():
        match = COVERAGE_LINE.match(line.strip())
        if not match:
            continue
        name, statements, missing, percent = match.groups()
        if name == "TOTAL":
            total = float(percent)
            continue
        module = module_of(name)
        item = per_module.setdefault(module, [0, 0])
        item[0] += int(statements)
        item[1] += int(missing)
    coverage = {
        module: (100.0 * (stmts - miss) / stmts if stmts else 100.0)
        for module, (stmts, miss) in per_module.items()
    }
    return total, coverage


def git_commit():
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=10
        )
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def sha512(path: Path):
    digest = hashlib.sha512()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fmt_pct(value):
    return "—" if value is None else f"{value:.1f}%".replace(".", ",")


def fmt_time(seconds):
    return f"{seconds:.1f} s".replace(".", ",")


def build_report(stats, timestamp, total_cov, module_cov, commit, code_hash):
    totals = _empty()
    for item in stats.values():
        for key in totals:
            totals[key] += item[key]
    ok = totals["failed"] == 0 and totals["errors"] == 0
    executed = timestamp or datetime.now().isoformat(timespec="seconds")
    try:
        executed = datetime.fromisoformat(executed).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        pass

    lines = [
        "# Relatório de testes automatizados",
        "",
        "Sistema de Controladoria de Laboratórios — UEMASUL",
        "",
        "| Item | Valor |",
        "|---|---|",
        f"| Data da execução | {executed} |",
        f"| Versão (commit) | {commit or 'não informado'} |",
    ]
    if code_hash:
        lines.append(f"| Resumo digital SHA-512 do código-fonte | `{code_hash}` |")
    lines += [
        "| Ambiente | Imagem Docker de produção · Python 3.14 · Django 6.1.1 · PostgreSQL 17 |",
        f"| Testes executados | {totals['total']} |",
        f"| Aprovados | {totals['passed']} |",
        f"| Reprovados | {totals['failed'] + totals['errors']} |",
        f"| Ignorados | {totals['skipped']} |",
        f"| Cobertura do código | {fmt_pct(total_cov)} |",
        f"| Tempo total | {fmt_time(totals['time'])} |",
        f"| Resultado | {'**TODOS OS TESTES APROVADOS**' if ok else '**HÁ TESTES REPROVADOS**'} |",
        "",
        "## Resultado por módulo",
        "",
        "| Módulo | Testes | Aprovados | Reprovados | Cobertura |",
        "|---|---:|---:|---:|---:|",
    ]
    for module, item in stats.items():
        lines.append(
            f"| {label(module)} | {item['total']} | {item['passed']} | "
            f"{item['failed'] + item['errors']} | {fmt_pct(module_cov.get(module))} |"
        )
    lines.append(
        f"| **Total** | **{totals['total']}** | **{totals['passed']}** | "
        f"**{totals['failed'] + totals['errors']}** | **{fmt_pct(total_cov)}** |"
    )
    lines += [
        "",
        "Cobertura: proporção das linhas do código da aplicação executadas pelos testes "
        "(migrações de banco e os próprios testes não entram no cálculo).",
        "",
    ]
    return "\n".join(lines), ok


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--pasta", default="relatorios", help="pasta com testes.xml e cobertura.txt"
    )
    parser.add_argument("--codigo", help="arquivo do código-fonte registrado (calcula o SHA-512)")
    parser.add_argument("--commit", help="identificador da versão (padrão: git rev-parse HEAD)")
    args = parser.parse_args()

    folder = Path(args.pasta)
    xml_path = folder / "testes.xml"
    if not xml_path.exists():
        sys.exit(f"Não encontrei {xml_path}. Gere os relatórios dos testes primeiro.")

    stats, timestamp = read_tests(xml_path)
    total_cov, module_cov = read_coverage(folder / "cobertura.txt")
    code_hash = sha512(Path(args.codigo)) if args.codigo else None
    report, ok = build_report(
        stats, timestamp, total_cov, module_cov, args.commit or git_commit(), code_hash
    )

    output = folder / "relatorio-testes.md"
    output.write_text(report, encoding="utf-8")
    print(report)
    print(f"Relatório salvo em {output}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
