"""Configurações comuns a todos os ambientes.

Valores sensíveis ou que mudam por ambiente vêm de variáveis de ambiente
(arquivo .env em desenvolvimento). Veja .env.example.
"""

from pathlib import Path

from decouple import Csv, config
from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# ---------------------------------------------------------------------------
# Núcleo
# ---------------------------------------------------------------------------
SECRET_KEY = config("SECRET_KEY")
DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv())
CSRF_TRUSTED_ORIGINS = config("CSRF_TRUSTED_ORIGINS", default="", cast=Csv())

SITE_NAME = config("SITE_NAME", default="Laboratórios UEMASUL")
# Endereço público do sistema, usado nos links dos e-mails.
SITE_URL = config("SITE_URL", default="http://localhost:8000").rstrip("/")
ADMIN_URL = config("ADMIN_URL", default="admin/")

# ---------------------------------------------------------------------------
# Aplicações
# ---------------------------------------------------------------------------
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Recursos do PostgreSQL (índice GIN/trigram usado na busca de equipamentos).
    "django.contrib.postgres",
]

THIRD_PARTY_APPS = [
    # Login com Google institucional (seção 4.2). Apenas o login social do
    # allauth é usado; entrar, cadastro e senhas continuam nas telas próprias.
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
]

# Os demais apps (organization, inventory, loans, notifications, audit,
# reports, scheduling) entram nas etapas seguintes da implementação.
LOCAL_APPS = [
    "apps.core",
    "apps.accounts",
    "apps.organization",
    "apps.inventory",
    "apps.loans",
    "apps.notifications",
    "apps.audit",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

AUTH_USER_MODEL = "accounts.User"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.core.middleware.RateLimitMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "apps.organization.policies.PolicyCacheMiddleware",
    "apps.audit.context.AuditMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.site",
                "apps.accounts.context_processors.navigation",
                "apps.loans.context_processors.loans",
            ],
        },
    },
]

# ---------------------------------------------------------------------------
# Banco de dados (PostgreSQL em todos os ambientes)
# ---------------------------------------------------------------------------
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("DB_NAME", default="lab"),
        "USER": config("DB_USER", default="lab"),
        "PASSWORD": config("DB_PASSWORD", default="lab"),
        "HOST": config("DB_HOST", default="localhost"),
        "PORT": config("DB_PORT", default=5432, cast=int),
        "CONN_MAX_AGE": config("DB_CONN_MAX_AGE", default=60, cast=int),
        "CONN_HEALTH_CHECKS": True,
    }
}

# ---------------------------------------------------------------------------
# Autenticação e senhas
# ---------------------------------------------------------------------------
AUTHENTICATION_BACKENDS = ["apps.accounts.authentication.IdentifierBackend"]
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:home"
LOGOUT_REDIRECT_URL = "core:home"

# Bloqueio temporário por excesso de tentativas (seção 4.2). Estes valores
# passarão a ser editáveis pelo ADM quando os parâmetros do sistema forem
# implementados.
LOGIN_MAX_FAILURES = 5
LOGIN_LOCKOUT_MINUTES = 15
LOGIN_MAX_FAILURES_PER_IP = 20
# Ative apenas atrás de um proxy confiável que preencha X-Forwarded-For.
TRUST_X_FORWARDED_FOR = config("TRUST_X_FORWARDED_FOR", default=False, cast=bool)

# Validade dos links de redefinição de senha (inclui o link de boas-vindas
# enviado a usuários cadastrados pela equipe).
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24 * 3  # 3 dias

# Verificação em duas etapas: tempo para concluir o login após a senha e
# número de códigos errados aceitos antes de exigir novo login.
TWO_FACTOR_PENDING_MINUTES = 10
TWO_FACTOR_MAX_FAILURES = 5
TWO_FACTOR_ISSUER = "Laboratórios UEMASUL"

# ---------------------------------------------------------------------------
# Prazos das etapas (seção 10.1), em horas corridas. Passarão a ser editáveis
# pelo ADM quando os parâmetros do sistema forem implementados.
# ---------------------------------------------------------------------------
WORKFLOW_REMINDER_HOURS = 48
WORKFLOW_INTERVENTION_HOURS = 72
WORKFLOW_EXPIRATION_HOURS = 120

# Empréstimos (seções 8 e 14).
LOAN_MAX_DAYS = 30  # prazo máximo que o requerente pode pedir
LOAN_PICKUP_DAYS = 5  # pedido pronto e não retirado expira
LOAN_TERM_MAX_MB = 10  # tamanho máximo do termo assinado
LOAN_DUE_REMINDER_DAYS = 2  # lembrete antes do vencimento
LOAN_OVERDUE_REMINDER_EVERY_DAYS = 3  # repetição do aviso de atraso
EMAIL_MAX_ATTEMPTS = 5  # tentativas de envio de cada e-mail
LOAN_TERM_TEXT = (
    "Declaro ter recebido os equipamentos listados neste termo, em perfeitas condições de uso, "
    "e assumo a responsabilidade por sua guarda, conservação e devolução até a data indicada. "
    "Comprometo-me a comunicar imediatamente ao laboratório qualquer dano, perda ou defeito, "
    "ciente de que o descumprimento destas condições pode resultar em bloqueio para novas "
    "requisições e nas medidas administrativas cabíveis."
)

# ---------------------------------------------------------------------------
# Login com Google institucional (django-allauth)
# ---------------------------------------------------------------------------
GOOGLE_CLIENT_ID = config("GOOGLE_CLIENT_ID", default="")
GOOGLE_CLIENT_SECRET = config("GOOGLE_CLIENT_SECRET", default="")
GOOGLE_ALLOWED_DOMAIN = config("GOOGLE_ALLOWED_DOMAIN", default="uemasul.edu.br").lower()
# O botão "Entrar com Google" só aparece quando as credenciais estão configuradas.
GOOGLE_LOGIN_ENABLED = bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)

ACCOUNT_ADAPTER = "apps.accounts.allauth_adapters.AccountAdapter"
SOCIALACCOUNT_ADAPTER = "apps.accounts.allauth_adapters.SocialAccountAdapter"
ACCOUNT_USER_MODEL_USERNAME_FIELD = None  # o modelo não tem username
ACCOUNT_USER_MODEL_EMAIL_FIELD = "email"
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*"]
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_EMAIL_VERIFICATION = "none"  # o Google já verifica o e-mail
SOCIALACCOUNT_AUTO_SIGNUP = False  # sempre pede CPF e telefone no primeiro acesso
SOCIALACCOUNT_EMAIL_AUTHENTICATION = False  # a ligação por e-mail é feita no adaptador
SOCIALACCOUNT_LOGIN_ON_GET = False  # o login com Google exige POST (proteção CSRF)
SOCIALACCOUNT_STORE_TOKENS = False
SOCIALACCOUNT_FORMS = {"signup": "apps.accounts.forms.GoogleSignupForm"}
SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "SCOPE": ["openid", "email", "profile"],
        "AUTH_PARAMS": {"hd": GOOGLE_ALLOWED_DOMAIN, "prompt": "select_account"},
        "OAUTH_PKCE_ENABLED": True,
        "APPS": (
            [{"client_id": GOOGLE_CLIENT_ID, "secret": GOOGLE_CLIENT_SECRET, "key": ""}]
            if GOOGLE_LOGIN_ENABLED
            else []
        ),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------------------------------------------------------
# Internacionalização
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Fortaleza"  # fuso do Maranhão (UTC-3, sem horário de verão)
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Arquivos estáticos e de mídia
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

# Mídia pública (ex.: fotos de equipamentos).
MEDIA_URL = "media/"
MEDIA_ROOT = config("MEDIA_ROOT", default=str(BASE_DIR / "media"))

# Mídia privada (ex.: termos de responsabilidade assinados). Nunca é servida
# por URL pública: o acesso passa sempre por uma view com verificação de
# permissão (especificação, seção 8.4).
PRIVATE_MEDIA_ROOT = config("PRIVATE_MEDIA_ROOT", default=str(BASE_DIR / "private_media"))

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "private": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": PRIVATE_MEDIA_ROOT, "base_url": None},
    },
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# ---------------------------------------------------------------------------
# E-mail (formato MAILERS do Django 6.1)
# ---------------------------------------------------------------------------
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {
            "host": config("EMAIL_HOST", default="localhost"),
            "port": config("EMAIL_PORT", default=25, cast=int),
            "username": config("EMAIL_HOST_USER", default="") or None,
            "password": config("EMAIL_HOST_PASSWORD", default="") or None,
            "use_tls": config("EMAIL_USE_TLS", default=False, cast=bool),
            "use_ssl": config("EMAIL_USE_SSL", default=False, cast=bool),
            "timeout": config("EMAIL_TIMEOUT", default=10, cast=int),
        },
    },
}
DEFAULT_FROM_EMAIL = config(
    "DEFAULT_FROM_EMAIL", default="Laboratórios UEMASUL <no-reply@uemasul.edu.br>"
)
SERVER_EMAIL = DEFAULT_FROM_EMAIL
EMAIL_SUBJECT_PREFIX = "[Laboratórios UEMASUL] "

# ---------------------------------------------------------------------------
# Segurança comum
# ---------------------------------------------------------------------------
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = config("SESSION_COOKIE_AGE", default=60 * 60 * 8, cast=int)  # 8 horas
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

# Política de Segurança de Conteúdo (CSP): o navegador só executa scripts
# servidos pelo próprio sistema. Nenhum JavaScript fica embutido no HTML.
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF],
    # Atributos style="..." dos templates; CSS só pode ser injetado como estilo,
    # não executa código.
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],
    # data: é usado pelos ícones internos do Bootstrap (setas, caixas de seleção).
    "img-src": [CSP.SELF, "data:"],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
    # O login com Google envia o formulário ao sistema, que redireciona ao Google.
    "form-action": [CSP.SELF, "https://accounts.google.com"],
}
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"

# ---------------------------------------------------------------------------
# Limites de requisições (proteção contra abuso; a primeira barreira deve ser
# o servidor web da hospedagem — veja docs/desempenho-e-seguranca.md)
# ---------------------------------------------------------------------------
RATE_LIMIT_ENABLED = config("RATE_LIMIT_ENABLED", default=True, cast=bool)
RATE_LIMIT_PER_MINUTE = config("RATE_LIMIT_PER_MINUTE", default=120, cast=int)

# Cache em memória de cada processo: contadores de limite e a lista pública.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "lab-uemasul",
        "OPTIONS": {"MAX_ENTRIES": 20000},
    }
}
# Lista pública de equipamentos para visitantes sem login (segundos; 0 = sem cache).
PUBLIC_LIST_CACHE_SECONDS = config("PUBLIC_LIST_CACHE_SECONDS", default=60, cast=int)

# ---------------------------------------------------------------------------
# Envios de arquivos
# ---------------------------------------------------------------------------
UPLOAD_IMAGE_MAX_MB = 5
UPLOAD_IMAGE_EXTENSIONS = ["jpg", "jpeg", "png", "webp"]
IMPORT_MAX_MB = 5
IMPORT_MAX_UNCOMPRESSED_MB = 50  # proteção contra planilhas "bomba"
IMAGE_MAX_PIXELS = 40_000_000  # imagens gigantes são recusadas antes de abrir

# ---------------------------------------------------------------------------
# E-mails: "queue" registra e envia em segundo plano pelas rotinas automáticas
# (a tela responde na hora); "immediate" envia durante a própria ação.
# ---------------------------------------------------------------------------
EMAIL_DELIVERY = config("EMAIL_DELIVERY", default="queue")

# ---------------------------------------------------------------------------
# Logs
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
    },
    "root": {"handlers": ["console"], "level": config("LOG_LEVEL", default="INFO")},
    "loggers": {
        # Eventos de segurança: limites atingidos, bloqueios, envios recusados.
        "apps.security": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
