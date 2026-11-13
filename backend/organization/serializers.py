"""Serializers dos catálogos da organização (setores e tipos de equipamento)."""

from rest_framework import serializers

from .models import EquipmentType, Sector


class CatalogSerializer(serializers.ModelSerializer):
    """Base comum: define os campos expostos; cada filho informa o seu model."""

    class Meta:
        """Campos dos catálogos; ID e data de criação são gerados pelo servidor."""

        fields = ["id", "name", "active", "created_at"]
        read_only_fields = ["id", "created_at"]


class SectorSerializer(CatalogSerializer):
    """Serializer de setores."""

    class Meta(CatalogSerializer.Meta):
        """Reaproveita os campos da base para o model Sector."""

        model = Sector


class EquipmentTypeSerializer(CatalogSerializer):
    """Serializer de tipos de equipamento."""

    class Meta(CatalogSerializer.Meta):
        """Reaproveita os campos da base para o model EquipmentType."""

        model = EquipmentType
