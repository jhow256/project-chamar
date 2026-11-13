"""Configuração do painel administrativo (/admin) para os logs de auditoria."""

from django.contrib import admin
from .models import AuditLog

@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Tela de consulta dos logs de auditoria no /admin, somente para leitura.

    O log é imutável: nem o administrador pode criar, alterar ou excluir
    registros por esta tela, o que preserva a confiabilidade da trilha.
    """

    list_display = ["action", "resource", "user", "created_at"]
    readonly_fields = ["user", "action", "resource", "ip_hash", "details", "created_at"]
    # Os três métodos abaixo retornam False para bloquear inclusão, edição e
    # exclusão de registros pelo painel administrativo.
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
