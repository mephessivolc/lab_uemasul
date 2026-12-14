"""Teste de carga com Locust: simula visitantes e usuários logados.

Como executar (fora do container da aplicação):

    pip install locust
    LOADTEST_USERS="usuario1@exemplo.com:senha1,usuario2@exemplo.com:senha2" \
        locust -f loadtest/locustfile.py --host http://localhost:8000

Abra http://localhost:8089, informe 100 usuários e uma taxa de entrada
(ex.: 10 por segundo) e acompanhe os tempos de resposta.

Recomendações:
- Use contas de teste SEM verificação em duas etapas e sem exigência de Google.
- Cada conta tem o limite geral de requisições por minuto. Crie várias contas
  ou rode com RATE_LIMIT_ENABLED=False no .env para medir só a capacidade.
- Rode contra o ambiente de produção (Gunicorn), não contra o runserver.
"""

import itertools
import os
import random
import re

from locust import HttpUser, between, task

CSRF = re.compile(r'name="csrfmiddlewaretoken" value="([^"]+)"')
DETAIL = re.compile(r'href="/equipamentos/(\d+)/"')
ACCOUNTS = [
    tuple(item.split(":", 1))
    for item in os.environ.get("LOADTEST_USERS", "").split(",")
    if ":" in item
]
_next_account = itertools.cycle(ACCOUNTS) if ACCOUNTS else None
SEARCHES = ["multi", "fonte", "kit", "optica", "cabo", "balanca"]


class Visitante(HttpUser):
    """Quem só consulta a lista pública de equipamentos."""

    weight = 2
    wait_time = between(2, 6)

    @task(4)
    def lista(self):
        self.client.get("/equipamentos/")

    @task(2)
    def busca(self):
        self.client.get(f"/equipamentos/?q={random.choice(SEARCHES)}", name="/equipamentos/?q=")

    @task(1)
    def inicio(self):
        self.client.get("/")


# Só existe se houver contas de teste informadas em LOADTEST_USERS.
if ACCOUNTS:

    class UsuarioLogado(HttpUser):
        """Quem entra no sistema, navega, consulta pedidos e usa o carrinho."""

        weight = 1
        wait_time = between(3, 8)

        def on_start(self):
            email, password = next(_next_account)
            page = self.client.get("/entrar/")
            token = CSRF.search(page.text).group(1)
            self.client.post(
                "/entrar/",
                {"username": email, "password": password, "csrfmiddlewaretoken": token},
                headers={"Referer": f"{self.host}/entrar/"},
            )
            self.equipment_ids = []

        @task(4)
        def lista(self):
            response = self.client.get("/equipamentos/")
            self.equipment_ids = DETAIL.findall(response.text) or self.equipment_ids

        @task(3)
        def detalhe(self):
            if self.equipment_ids:
                pk = random.choice(self.equipment_ids)
                self.client.get(f"/equipamentos/{pk}/", name="/equipamentos/[id]/")

        @task(2)
        def meus_pedidos(self):
            self.client.get("/emprestimos/meus/")

        @task(1)
        def carrinho(self):
            self.client.get("/emprestimos/carrinho/")
