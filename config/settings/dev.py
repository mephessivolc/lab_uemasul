"""Desenvolvimento local (Docker Compose ou máquina local)."""

from .base import *  # noqa: F403
from .base import MAILERS, config

DEBUG = config("DEBUG", default=True, cast=bool)
ALLOWED_HOSTS = ["*"]

# E-mails capturados pelo Mailpit (http://localhost:8025): nada é enviado de verdade.
MAILERS["default"]["OPTIONS"].update(
    host=config("EMAIL_HOST", default="mailpit"),
    port=config("EMAIL_PORT", default=1025, cast=int),
)
