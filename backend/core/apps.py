"""Configuração do app core (componentes compartilhados: permissões, erros, paginação, logs)."""

from django.apps import AppConfig
class CoreConfig(AppConfig):
    """Registra o app core no Django e define o tipo padrão de chave primária."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "core"
