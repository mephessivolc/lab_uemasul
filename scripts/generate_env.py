#!/usr/bin/env python
"""Gera o arquivo .env do projeto com segredos criados localmente.

Os segredos (SECRET_KEY, senha do banco e caminho do painel administrativo)
são gerados pelo módulo `secrets` do Python, que usa o gerador criptográfico
do sistema operacional. Nada é baixado ou enviado pela rede, e nenhum segredo
é exibido no terminal.

Uso:
    python scripts/generate_env.py                       # desenvolvimento
    python scripts/generate_env.py --prod --hosts lab.uemasul.edu.br
    python scripts/generate_env.py --prod --hosts lab.uemasul.edu.br --db-host 10.0.0.5

Atenção: o PostgreSQL oficial do Docker só aplica a senha na PRIMEIRA
inicialização do volume de dados. Gerar um novo .env depois disso cria uma
senha diferente da que está no banco (veja a mensagem exibida com --force).
"""

import argparse
import os
import secrets
import stat
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def build_env(args: argparse.Namespace) -> str:
    production = args.prod
    hosts = [h.strip() for h in args.hosts.split(",") if h.strip()]

    secret_key = secrets.token_urlsafe(50)
    # token_urlsafe usa apenas letras, números, "-" e "_": evita problemas com
    # caracteres especiais em URLs de conexão, no shell e no Docker Compose.
    db_password = args.db_password or secrets.token_urlsafe(32)
    admin_url = f"painel-{secrets.token_hex(6)}/" if production else "admin/"
    site_url = f"https://{hosts[0]}" if production else "http://localhost:8000"

    if production:
        settings_module = "config.settings.prod"
        csrf_origins = ",".join(f"https://{h}" for h in hosts)
        email_block = (
            "# Preencha com os dados do SMTP institucional quando a hospedagem for definida.\n"
            "EMAIL_HOST=\n"
            "EMAIL_PORT=587\n"
            "EMAIL_HOST_USER=\n"
            "EMAIL_HOST_PASSWORD=\n"
            "EMAIL_USE_TLS=True\n"
        )
    else:
        settings_module = "config.settings.dev"
        csrf_origins = ""
        email_block = (
            "# Mailpit (Docker Compose): os e-mails aparecem em http://localhost:8025\n"
            "EMAIL_HOST=mailpit\n"
            "EMAIL_PORT=1025\n"
            "EMAIL_HOST_USER=\n"
            "EMAIL_HOST_PASSWORD=\n"
            "EMAIL_USE_TLS=False\n"
        )

    environment = "produção" if production else "desenvolvimento"
    return f"""# Gerado por scripts/generate_env.py — ambiente: {environment}
# NÃO versione este arquivo e guarde uma cópia em local seguro (cofre de senhas).

DJANGO_SETTINGS_MODULE={settings_module}
SECRET_KEY={secret_key}
DEBUG={"False" if production else "True"}
ALLOWED_HOSTS={",".join(hosts)}
CSRF_TRUSTED_ORIGINS={csrf_origins}
ADMIN_URL={admin_url}
SITE_URL={site_url}

# Banco de dados (PostgreSQL). No Docker Compose, DB_HOST=db.
DB_NAME={args.db_name}
DB_USER={args.db_user}
DB_PASSWORD={db_password}
DB_HOST={args.db_host}
DB_PORT={args.db_port}

# E-mail
{email_block}DEFAULT_FROM_EMAIL=Laboratórios UEMASUL <no-reply@uemasul.edu.br>

# Login com Google institucional (docs/login-google.md). Vazio = desativado.
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_ALLOWED_DOMAIN=uemasul.edu.br

# Arquivos enviados pelos usuários
MEDIA_ROOT=/app/media
PRIVATE_MEDIA_ROOT=/app/private_media
"""


def write_private_file(path: Path, content: str) -> None:
    """Grava o arquivo já com permissão 600 (leitura e escrita só do dono).

    O arquivo é criado com a permissão restrita desde o início, sem um
    intervalo em que outros usuários do servidor pudessem lê-lo.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(path, flags, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(content)
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)  # garante 600 se o arquivo já existia


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Gera o arquivo .env do projeto.")
    parser.add_argument("--prod", action="store_true", help="gera configuração de produção")
    parser.add_argument(
        "--hosts",
        default="localhost,127.0.0.1",
        help="domínios/IPs aceitos, separados por vírgula (obrigatório em produção)",
    )
    parser.add_argument("--output", default=str(PROJECT_ROOT / ".env"), help="arquivo de saída")
    parser.add_argument("--force", action="store_true", help="sobrescreve um .env existente")
    parser.add_argument("--db-name", default="lab")
    parser.add_argument("--db-user", default="lab")
    parser.add_argument("--db-host", default="db", help='padrão "db" (serviço do Docker Compose)')
    parser.add_argument("--db-port", default="5432")
    parser.add_argument(
        "--db-password",
        default=None,
        help="use apenas se o banco for fornecido pela TI com senha já definida; "
        "caso contrário a senha é gerada automaticamente",
    )
    args = parser.parse_args(argv)
    if args.prod and args.hosts == "localhost,127.0.0.1":
        parser.error("em produção, informe o domínio com --hosts (ex.: --hosts lab.uemasul.edu.br)")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    output = Path(args.output)

    if output.exists() and not args.force:
        print(
            f"O arquivo {output} já existe e não foi alterado.\n"
            "Use --force para sobrescrever (leia o aviso sobre o banco antes).",
            file=sys.stderr,
        )
        return 1

    write_private_file(output, build_env(args))

    print(f"Arquivo {output} gerado com permissão 600 (somente o dono lê e escreve).")
    print("Nenhum segredo foi exibido; consulte o arquivo para ver os valores gerados.")
    if args.prod:
        print("Produção: o painel administrativo usa um caminho aleatório (variável ADMIN_URL).")
        print("Produção: preencha as variáveis EMAIL_* com o SMTP institucional.")
    if args.force:
        print(
            "\nAVISO: se o banco já foi inicializado, ele continua com a senha antiga.\n"
            "  - Desenvolvimento: recrie o volume (apaga os dados de teste):\n"
            "      docker compose down -v && docker compose up --build\n"
            "  - Produção: NÃO apague o volume. Atualize a senha no banco para a nova:\n"
            "      docker compose exec db psql -U <DB_USER> -d <DB_NAME> "
            "-c \"ALTER USER <DB_USER> WITH PASSWORD '<nova senha do .env>';\""
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
