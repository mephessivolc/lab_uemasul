"""Execução dos testes automatizados (pytest)."""

from .base import *  # noqa: F403

DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost"]

# Hash rápido: acelera a criação de usuários nos testes.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# E-mails ficam em memória (django.core.mail.outbox).
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "private": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# Os testes ligam estes recursos individualmente quando precisam deles.
RATE_LIMIT_ENABLED = False
PUBLIC_LIST_CACHE_SECONDS = 0
EMAIL_DELIVERY = "immediate"
