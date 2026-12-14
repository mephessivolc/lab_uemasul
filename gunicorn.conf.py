"""Configuração do Gunicorn (servidor da aplicação em produção).

Padrão pensado para um servidor de 2 vCPUs e 2 GB de RAM atendendo cerca de
100 usuários simultâneos: 3 processos × 4 threads = 12 requisições em
paralelo. Ajuste pelas variáveis de ambiente, sem mudar o código.
"""

import os

bind = os.environ.get("GUNICORN_BIND", "0.0.0.0:8000")
workers = int(os.environ.get("GUNICORN_WORKERS", "3"))
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
worker_class = "gthread"

# Requisição que demora mais que isso é interrompida (protege contra travamentos).
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "30"))
graceful_timeout = 30
keepalive = 5

# Recicla cada processo periodicamente, evitando acúmulo de memória.
max_requests = int(os.environ.get("GUNICORN_MAX_REQUESTS", "1000"))
max_requests_jitter = 100

# Cabeçalhos X-Forwarded-* só são aceitos do proxy (Nginx) informado.
forwarded_allow_ips = os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1")

accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("GUNICORN_LOG_LEVEL", "info")
