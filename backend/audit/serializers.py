"""Serializer dos logs de auditoria expostos pela API."""

from rest_framework import serializers
from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    """Converte um AuditLog em JSON.

    Expõe apenas o ID do usuário (e não seus dados pessoais) e o hash do IP.
    """

    user_id = serializers.UUIDField(read_only=True)
    class Meta:
        """Campos do log retornados pela API."""

        model = AuditLog
        fields = ["id", "user_id", "action", "resource", "ip_hash", "details", "created_at"]
