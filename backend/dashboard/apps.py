"""Configuração do app dashboard (indicadores e relatórios dos chamados)."""

from django.apps import AppConfig
class DashboardConfig(AppConfig):
    """Registra o app dashboard no Django e define o tipo padrão de chave primária."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "dashboard"
