"""Configuração do app audit (trilha de auditoria das ações do sistema)."""

from django.apps import AppConfig
class AuditConfig(AppConfig):
    """Registra o app audit no Django e define o tipo padrão de chave primária."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "audit"
