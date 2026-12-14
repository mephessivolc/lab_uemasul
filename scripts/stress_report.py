"""Resume o resultado do teste de estresse (scripts/stress_test.sh).

Lê as estatísticas do Locust e o registro de recursos dos containers e
compara com os critérios de aceitação (docs/teste-de-estresse.md).
"""

import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

P95_LIMIT_MS = 1000
FAILURE_LIMIT = 0.0  # proporção de falhas aceita
MEMORY_ALERT = 0.85  # alerta se algum container passar de 85% do limite

folder = Path(sys.argv[1] if len(sys.argv) > 1 else "loadtest/resultados")
stats_file = folder / "estresse_stats.csv"
if not stats_file.exists():
    sys.exit(f"Arquivo não encontrado: {stats_file}")

rows = list(csv.DictReader(stats_file.open(encoding="utf-8")))
total = next((row for row in rows if row["Name"] == "Aggregated"), None)
if total is None:
    sys.exit("O arquivo do Locust não tem a linha de totais (Aggregated).")

requests = int(total["Request Count"])
failures = int(total["Failure Count"])
p95 = float(total["95%"])
median = float(total["Median Response Time"])
rate = float(total["Requests/s"])
failure_ratio = failures / requests if requests else 1.0

print(f"Requisições: {requests}  ({rate:.1f} por segundo)")
print(f"Falhas: {failures}  ({failure_ratio:.2%})")
print(f"Tempo de resposta: mediana {median:.0f} ms, 95% em até {p95:.0f} ms")
print()
print("Páginas mais lentas (95%):")
pages = sorted(
    (row for row in rows if row["Name"] != "Aggregated"),
    key=lambda row: float(row["95%"] or 0),
    reverse=True,
)
for row in pages[:5]:
    print(f"  {float(row['95%'] or 0):>7.0f} ms  {row['Type']} {row['Name']}")

UNITS = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3}


def to_bytes(text):
    match = re.match(r"([\d.]+)\s*([KMG]?i?B)", text.strip())
    if not match:
        return 0.0
    return float(match.group(1)) * UNITS.get(match.group(2), 1)


peaks = defaultdict(lambda: {"cpu": 0.0, "mem": 0.0, "limit": 0.0})
resources = folder / "recursos.csv"
if resources.exists():
    for line in list(csv.reader(resources.open(encoding="utf-8"), delimiter=";"))[1:]:
        if len(line) < 4:
            continue
        _, name, cpu, memory = line[:4]
        used, _, limit = memory.partition("/")
        peak = peaks[name]
        peak["cpu"] = max(peak["cpu"], float(cpu.rstrip("%") or 0))
        peak["mem"] = max(peak["mem"], to_bytes(used))
        peak["limit"] = to_bytes(limit) or peak["limit"]

memory_alerts = []
if peaks:
    print()
    print("Pico de recursos por container (CPU: 100% = 1 vCPU):")
    for name, peak in sorted(peaks.items()):
        usage = peak["mem"] / peak["limit"] if peak["limit"] else 0
        print(
            f"  {name:<32} CPU {peak['cpu']:>6.1f}%   memória {peak['mem'] / 1024**2:>6.0f} MB"
            f" de {peak['limit'] / 1024**2:.0f} MB ({usage:.0%})"
        )
        if usage > MEMORY_ALERT:
            memory_alerts.append(name)

print()
ok = p95 <= P95_LIMIT_MS and failure_ratio <= FAILURE_LIMIT
print("Critérios: 95% das respostas em até 1 s e nenhuma falha.")
print("RESULTADO: APROVADO" if ok else "RESULTADO: REPROVADO")
if memory_alerts:
    print("Atenção: memória acima de 85% do limite em: " + ", ".join(memory_alerts))
sys.exit(0 if ok else 1)
