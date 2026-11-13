"""Endpoint da API para consulta dos logs de auditoria."""

from rest_framework import viewsets
from core.permissions import IsAdmin
from .models import AuditLog
from .serializers import AuditLogSerializer


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """Listagem e detalhe dos logs de auditoria, somente leitura e restrito a administradores.

    Permite filtrar por ação e usuário e pesquisar pelo recurso afetado.
    """

    queryset = AuditLog.objects.select_related("user").all()
    serializer_class = AuditLogSerializer
    permission_classes = [IsAdmin]
    filterset_fields = ["action", "user"]
    search_fields = ["resource"]
