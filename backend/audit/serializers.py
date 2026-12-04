"""Serializer dos logs de auditoria expostos pela API."""

from rest_framework import serializers
from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    """Converte um AuditLog em JSON.

    Expõe apenas o ID do usuário (e não seus dados pessoais) e o hash do IP.
    """

    user_id = serializers.UUIDField(read_only=True)
    # Nome de quem executou a ação, para a tela de auditoria (só administradores
    # acessam este endpoint). Fica vazio nas ações anônimas, como login com falha.
    user_name = serializers.CharField(source="user.name", read_only=True, default=None)

    class Meta:
        """Campos do log retornados pela API."""

        model = AuditLog
        fields = ["id", "user_id", "user_name", "action", "resource", "ip_hash", "details", "created_at"]
