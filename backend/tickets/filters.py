"""Filtros aceitos na listagem de chamados (parâmetros de query string)."""

import django_filters
from .models import Ticket


class TicketFilter(django_filters.FilterSet):
    """Filtros da listagem /api/v1/tickets/.

    Além dos filtros exatos por status, urgência, prioridade, categoria,
    tipo de equipamento, setor e técnico, permite limitar por intervalo de
    datas de abertura com ?data_inicio=AAAA-MM-DD e ?data_fim=AAAA-MM-DD
    (ambas inclusivas, comparando apenas a data).
    """

    data_inicio = django_filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    data_fim = django_filters.DateFilter(field_name="created_at", lookup_expr="date__lte")

    class Meta:
        """Campos com filtro por igualdade exata."""

        model = Ticket
        fields = {"status": ["exact"], "urgency_perceived": ["exact"], "priority": ["exact"], "category": ["exact"], "equipment_type": ["exact"], "sector": ["exact"], "technician": ["exact"]}
