"""Registro dos cadastros da organização (setores e tipos de equipamento) no painel /admin."""

from django.contrib import admin

from .models import EquipmentType, Sector

admin.site.register(Sector)
admin.site.register(EquipmentType)
