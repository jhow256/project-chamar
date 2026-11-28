"""Configuração do painel administrativo (/admin) para os chamados e seus dados relacionados."""

from django.contrib import admin

from .models import Attachment, Category, Comment, DuplicateLink, Ticket, TicketHistory


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    """Tela de administração dos chamados, com filtros e busca.

    Campos gerados automaticamente (número e datas de controle) são somente
    leitura, e a exclusão é bloqueada porque chamados não podem ser apagados.
    """

    list_display = ["number", "title", "status", "urgency_perceived", "priority", "equipment_type", "requester", "technician", "created_at"]
    list_filter = ["status", "urgency_perceived", "priority", "sector", "category", "equipment_type"]
    search_fields = ["number", "title", "description"]
    readonly_fields = ["number", "created_at", "updated_at", "resolved_at", "deleted_at"]

    def has_delete_permission(self, request, obj=None):
        """Remove a opção de excluir chamados no admin (exclusão apenas lógica)."""
        return False


# Registros simples, sem customização.
admin.site.register(Category)
admin.site.register(Comment)
admin.site.register(Attachment)


@admin.register(TicketHistory)
class TicketHistoryAdmin(admin.ModelAdmin):
    """Consulta do histórico de status dos chamados, somente leitura.

    Não permite incluir nem excluir registros, preservando a integridade do histórico.
    """

    list_display = ["ticket", "previous_status", "new_status", "changed_by", "created_at"]
    readonly_fields = ["ticket", "previous_status", "new_status", "changed_by", "details", "created_at"]

    def has_add_permission(self, request):
        """Impede criar registros de histórico manualmente."""
        return False

    def has_delete_permission(self, request, obj=None):
        """Impede excluir registros de histórico."""
        return False


@admin.register(DuplicateLink)
class DuplicateLinkAdmin(admin.ModelAdmin):
    """Consulta das duplicidades confirmadas, somente leitura.

    As ligações são criadas apenas pela API (confirm-duplicate) e não podem
    ser incluídas nem excluídas aqui, preservando o registro das confirmações.
    """

    list_display = ["ticket", "duplicate", "confirmed_by", "created_at"]
    readonly_fields = ["ticket", "duplicate", "confirmed_by", "created_at"]

    def has_add_permission(self, request):
        """Impede criar ligações manualmente."""
        return False

    def has_delete_permission(self, request, obj=None):
        """Impede excluir ligações."""
        return False
