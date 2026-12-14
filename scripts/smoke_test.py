"""Verificação rápida de uma instância em execução (homologação ou produção).

Uso (dentro do container da aplicação):
    python scripts/smoke_test.py [endereço]      # padrão: http://localhost:8000

Confere se a aplicação responde, se o banco está acessível, se as páginas
principais abrem, se os arquivos estáticos são servidos e se os cabeçalhos de
segurança estão presentes. Não altera nenhum dado.
"""

import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
HOST = "localhost"

CHECKS = [
    ("/saude/", 200, "aplicação e banco de dados"),
    ("/", 200, "página inicial"),
    ("/equipamentos/", 200, "lista pública de equipamentos"),
    ("/equipamentos/?q=teste", 200, "busca de equipamentos"),
    ("/entrar/", 200, "tela de entrada"),
    ("/cadastro/", 200, "autocadastro"),
    ("/emprestimos/meus/", 302, "página protegida redireciona para o login"),
    ("/static/js/app.js", 200, "arquivos estáticos"),
    ("/static/vendor/bootstrap-5.3.0/bootstrap.min.css", 200, "Bootstrap local"),
    ("/pagina-inexistente/", 404, "página 404"),
]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = urllib.request.build_opener(NoRedirect)


def fetch(path):
    # Simula o proxy HTTPS (Nginx): em produção, sem isso, tudo redirecionaria para https.
    headers = {"Host": HOST, "X-Forwarded-Proto": "https"}
    request = urllib.request.Request(BASE + path, headers=headers)
    try:
        with opener.open(request, timeout=15) as response:
            return response.status, response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.headers


failures = 0
for path, expected, description in CHECKS:
    status, headers = fetch(path)
    ok = status == expected
    failures += not ok
    mark = "OK  " if ok else "FALHA"
    print(f"[{mark}] {status} {path} — {description} (esperado {expected})")

status, headers = fetch("/")
for header in ("Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options"):
    ok = header in headers
    failures += not ok
    print(f"[{'OK  ' if ok else 'FALHA'}] cabeçalho {header}")

print()
if failures:
    print(f"{failures} verificação(ões) falharam.")
    sys.exit(1)
print("Todas as verificações passaram.")
