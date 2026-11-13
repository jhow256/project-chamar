"""Rotas do dashboard, incluídas em config/urls.py sob o prefixo /api/v1/dashboard/."""

from django.urls import path
from . import views

# Resumo geral, agrupamentos (setor, técnico, categoria), série diária e exportação CSV.
urlpatterns = [
    path("summary/", views.summary), path("by-sector/", views.by_sector),
    path("by-technician/", views.by_technician), path("by-category/", views.by_category),
    path("timeline/", views.timeline), path("export.csv", views.export_csv),
]
