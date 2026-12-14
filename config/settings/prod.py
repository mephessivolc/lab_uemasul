"""Produção. Todos os valores sensíveis vêm de variáveis de ambiente."""

from .base import *  # noqa: F403
from .base import DATABASES, MIDDLEWARE, STORAGES, config

DEBUG = False

# HTTPS (ajustável caso o proxy da hospedagem já faça o redirecionamento).
SECURE_SSL_REDIRECT = config("SECURE_SSL_REDIRECT", default=True, cast=bool)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Cookies só por HTTPS. SECURE_COOKIES=False existe APENAS para a homologação
# local em http://localhost (docker-compose.prod.yml); nunca no servidor real.
SESSION_COOKIE_SECURE = config("SECURE_COOKIES", default=True, cast=bool)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_HSTS_SECONDS = config("SECURE_HSTS_SECONDS", default=60 * 60 * 24 * 30, cast=int)
SECURE_HSTS_INCLUDE_SUBDOMAINS = config("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False, cast=bool)
SECURE_HSTS_PRELOAD = False

# WhiteNoise serve os arquivos estáticos logo após o SecurityMiddleware.
MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")

# Arquivos estáticos comprimidos e com hash no nome (servidos pelo WhiteNoise).
STORAGES["staticfiles"] = {
    "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
}

# HSTS em subdomínios e preload ficam desativados de propósito: os demais
# subdomínios da universidade não são controlados por este sistema.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]

# Pool de conexões com o PostgreSQL: conexões reaproveitadas entre requisições,
# com limite por processo (incompatível com conexões persistentes).
if config("DB_POOL", default=True, cast=bool):
    DATABASES["default"]["CONN_MAX_AGE"] = 0
    DATABASES["default"]["CONN_HEALTH_CHECKS"] = False
    DATABASES["default"]["OPTIONS"] = {
        "pool": {
            "min_size": config("DB_POOL_MIN", default=2, cast=int),
            "max_size": config("DB_POOL_MAX", default=4, cast=int),
            "timeout": 10,
        }
    }
