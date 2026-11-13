"""Configuração do app organization (setores e tipos de equipamento)."""

from django.apps import AppConfig
class OrganizationConfig(AppConfig):
    """Registra o app organization no Django e define o tipo padrão de chave primária."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "organization"
