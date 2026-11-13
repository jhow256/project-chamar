"""Endpoints da API para os catálogos da organização (setores e tipos de equipamento)."""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from audit.services import audit
from core.permissions import IsTechnician
from .models import EquipmentType, Sector
from .serializers import EquipmentTypeSerializer, SectorSerializer


class CatalogViewSet(viewsets.ModelViewSet):
    """ViewSet base para catálogos, com permissões e auditoria em comum.

    Qualquer usuário logado pode consultar (necessário para preencher os
    formulários de chamado), mas só técnicos e administradores podem criar
    ou editar. Não há exclusão (DELETE): itens são desativados.
    """

    http_method_names = ["get", "post", "patch", "head", "options"]
    # Valores usados para montar os registros de auditoria; sobrescritos nas subclasses.
    audit_resource = "catalog"
    audit_prefix = "CATALOG"

    def get_permissions(self):
        """Libera leitura para qualquer usuário logado e escrita apenas para técnicos/admins."""
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated()]
        return [IsTechnician()]

    def perform_create(self, serializer):
        """Cria o item e registra a criação na auditoria."""
        instance = serializer.save()
        audit(self.request, f"{self.audit_prefix}_CREATED", f"{self.audit_resource}:{instance.pk}")

    def perform_update(self, serializer):
        """Atualiza o item e registra na auditoria quais campos foram alterados."""
        instance = serializer.save()
        audit(
            self.request,
            f"{self.audit_prefix}_UPDATED",
            f"{self.audit_resource}:{instance.pk}",
            {"campos": sorted(serializer.validated_data)},
        )


class SectorViewSet(CatalogViewSet):
    """CRUD de setores (rota /api/v1/sectors/)."""

    queryset = Sector.objects.all()
    serializer_class = SectorSerializer
    audit_resource = "sector"
    audit_prefix = "SECTOR"


class EquipmentTypeViewSet(CatalogViewSet):
    """CRUD de tipos de equipamento (rota /api/v1/equipment-types/)."""

    queryset = EquipmentType.objects.all()
    serializer_class = EquipmentTypeSerializer
    audit_resource = "equipment-type"
    audit_prefix = "EQUIPMENT_TYPE"
