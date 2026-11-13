"""Configuração do app accounts (usuários, autenticação e consentimentos LGPD)."""

from django.apps import AppConfig
class AccountsConfig(AppConfig):
    """Registra o app accounts no Django e define o tipo padrão de chave primária."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"
