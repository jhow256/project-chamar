"""Configuração do app tickets (chamados, comentários, anexos e histórico)."""

from django.apps import AppConfig
class TicketsConfig(AppConfig):
    """Registra o app tickets no Django e define o tipo padrão de chave primária."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "tickets"
