"""Configurações centrais do projeto Django "Chamar" (sistema de chamados de TI).

Os valores sensíveis ou dependentes de ambiente (chave secreta, banco de
dados, hosts permitidos, flags de segurança) são lidos de variáveis de
ambiente, definidas no arquivo .env e repassadas pelo docker-compose. Os
valores padrão abaixo servem apenas para desenvolvimento local.
"""

import os
from datetime import timedelta
from pathlib import Path

# --- Caminhos e parâmetros básicos ---------------------------------------
# BASE_DIR aponta para a pasta "backend", usada para montar outros caminhos.
BASE_DIR = Path(__file__).resolve().parent.parent
# Chave usada pelo Django para assinar cookies, tokens e hashes. O valor
# padrão é inseguro e deve ser substituído via DJANGO_SECRET_KEY em produção.
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "dev-only-insecure-secret-key-change-in-production-2026",
)
# Modo de depuração: desligado por padrão; só ativa com DJANGO_DEBUG=1.
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
# Domínios aceitos no cabeçalho Host (lista separada por vírgulas).
ALLOWED_HOSTS = [x for x in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if x]

# --- Aplicações instaladas -----------------------------------------------
# Apps nativos do Django, bibliotecas de terceiros (DRF, JWT com blacklist,
# filtros e documentação OpenAPI) e os apps do próprio projeto.
INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "rest_framework", "rest_framework_simplejwt.token_blacklist",
    "django_filters", "drf_spectacular", "core", "organization", "accounts",
    "tickets", "dashboard", "audit",
]
# --- Middlewares ---------------------------------------------------------
# Camadas executadas em toda requisição, na ordem listada: cabeçalhos de
# segurança, arquivos estáticos (WhiteNoise), sessão, CSRF, autenticação e
# proteção contra clickjacking.
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware", "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware", "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
# --- Rotas, templates e servidores de aplicação --------------------------
# Templates são usados apenas pelo painel /admin; a API responde em JSON.
ROOT_URLCONF = "config.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [], "APP_DIRS": True,
              "OPTIONS": {"context_processors": ["django.template.context_processors.request",
              "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages"]}}]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# --- Banco de dados ------------------------------------------------------
# PostgreSQL, com credenciais vindas do ambiente. No Docker, o host é o
# nome do serviço do banco no docker-compose.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "chamar"),
        "USER": os.environ.get("POSTGRES_USER", "postgres"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}

# --- Autenticação e senhas -----------------------------------------------
# Usa o usuário customizado (login por e-mail e perfil de acesso).
AUTH_USER_MODEL = "accounts.User"
# Regras de senha: não parecida com dados do usuário, mínimo de 10
# caracteres, fora da lista de senhas comuns e não apenas numérica.
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Idioma e fuso horário -----------------------------------------------
# Datas são gravadas em UTC (USE_TZ) e exibidas no fuso de Manaus.
LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Manaus"
USE_I18N = True
USE_TZ = True
# --- Arquivos estáticos e de mídia ---------------------------------------
# Os estáticos (CSS/JS do /admin e da documentação) são coletados em
# STATIC_ROOT e servidos comprimidos pelo WhiteNoise.
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
# Anexos dos chamados ficam em pasta privada, sem URL pública: o download
# passa por uma view que verifica a permissão do usuário.
MEDIA_ROOT = BASE_DIR / "private_media"
MEDIA_URL = "/media/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# Argon2 é o algoritmo principal de hash de senhas; PBKDF2 fica como
# alternativa para verificar senhas antigas.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.Argon2PasswordHasher", "django.contrib.auth.hashers.PBKDF2PasswordHasher"]

# --- Django REST Framework -----------------------------------------------
# Padrões da API: autenticação por JWT, acesso exigindo login, paginação,
# filtros/busca/ordenação, geração de schema OpenAPI, formato padronizado de
# erros e limite de 3 pedidos de recuperação de senha por hora.
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "core.pagination.StandardPagination",
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend", "rest_framework.filters.SearchFilter", "rest_framework.filters.OrderingFilter"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "core.exceptions.api_exception_handler",
    "DEFAULT_THROTTLE_RATES": {"password_reset": "3/hour"},
}
# Proteção contra força bruta no login: 5 tentativas por IP e bloqueio de 20 minutos.
LOGIN_MAX_ATTEMPTS = int(os.environ.get("LOGIN_MAX_ATTEMPTS", "5"))
LOGIN_BLOCK_MINUTES = int(os.environ.get("LOGIN_BLOCK_MINUTES", "20"))
# --- Tokens JWT ----------------------------------------------------------
# Token de acesso curto (15 min) e de renovação longo (7 dias). A cada
# renovação um novo refresh token é emitido e o anterior vai para a blacklist.
SIMPLE_JWT = {"ACCESS_TOKEN_LIFETIME": timedelta(minutes=15), "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
              "ROTATE_REFRESH_TOKENS": True, "BLACKLIST_AFTER_ROTATION": True}
# --- Documentação da API (drf-spectacular / Swagger) ---------------------
SPECTACULAR_SETTINGS = {
    "TITLE": "Chamar API",
    "DESCRIPTION": "Sistema de chamados de TI",
    "VERSION": "1.0.0",
    # Nome fixo para o enum de prioridade, evitando nomes gerados automaticamente.
    "ENUM_NAME_OVERRIDES": {"PriorityEnum": "tickets.models.Ticket.Priority"},
}
# --- Segurança HTTP e cookies --------------------------------------------
# Frontend e API compartilham a mesma origem pelo Nginx, por isso não há CORS.
CSRF_TRUSTED_ORIGINS = [x for x in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if x]
# Fora do modo de depuração, cookies de sessão e CSRF só trafegam por HTTPS.
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
# Impede o navegador de "adivinhar" o tipo de conteúdo, limita o envio do
# Referer à própria origem e proíbe exibir as páginas dentro de iframes.
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# --- E-mail --------------------------------------------------------------
# Por padrão os e-mails (ex.: recuperação de senha) são apenas impressos no console.
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "nao-responda@chamar.local")
# Servidor SMTP, usado quando EMAIL_BACKEND for o de SMTP. Sem configuração,
# os valores padrão do Django (localhost:25) são mantidos.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "25"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "0") == "1"
# Liga ou desliga as notificações por e-mail dos chamados (tickets/notifications.py).
NOTIFICATIONS_ENABLED = os.environ.get("NOTIFICATIONS_ENABLED", "1") == "1"
# Endereço público do frontend, usado nos links dos e-mails (chamado e redefinição de senha).
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost")
# --- Configurações próprias do projeto -----------------------------------
# Define se o cookie do refresh token exige HTTPS (padrão: sim, fora do DEBUG).
REFRESH_COOKIE_SECURE = os.environ.get("REFRESH_COOKIE_SECURE", "1" if not DEBUG else "0") == "1"
# Salt usado no hash dos IPs gravados na auditoria e no bloqueio de login (LGPD).
AUDIT_IP_SALT = os.environ.get("AUDIT_IP_SALT", SECRET_KEY)
# Só confie no cabeçalho X-Forwarded-For quando houver um proxy (Nginx) à frente.
TRUST_X_FORWARDED_FOR = os.environ.get("TRUST_X_FORWARDED_FOR", "0") == "1"
# Limites de upload: arquivos de até 5 MB ficam em memória; o corpo total da
# requisição (sem contar arquivos) é limitado a 6 MB.
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024

# --- Logs ----------------------------------------------------------------
# Todos os logs vão para a saída padrão em formato JSON (core.logging),
# o que facilita a leitura com "docker compose logs".
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "core.logging.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
    "root": {"handlers": ["console"], "level": os.environ.get("DJANGO_LOG_LEVEL", "INFO")},
    "loggers": {"django.server": {"handlers": ["console"], "level": "INFO", "propagate": False}},
}
