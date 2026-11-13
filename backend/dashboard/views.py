"""Endpoints do dashboard gerencial (indicadores dos chamados).

Todos os endpoints são restritos a técnicos e administradores e aceitam um
filtro de período: um período pré-definido (?periodo=hoje|7d|30d|90d|tudo)
ou datas personalizadas (?data_inicio=AAAA-MM-DD&data_fim=AAAA-MM-DD).
Chamados excluídos logicamente (deleted_at preenchido) nunca entram nas contas.
"""

import csv
from datetime import datetime, timedelta
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from core.permissions import IsTechnician
from tickets.models import Ticket

# Status considerados "concluídos" para as métricas de resolução.
DONE = [Ticket.Status.RESOLVED, Ticket.Status.CLOSED]
# Quantidade de dias de cada período pré-definido.
PERIOD_DAYS = {"7d": 7, "30d": 30, "90d": 90}
# Data inicial usada para representar "todo o histórico".
ALL_TIME_START = datetime(2000, 1, 1)


def parse_date_param(request, name, end_of_day=False):
    """Lê uma data AAAA-MM-DD (ou data e hora ISO). Datas finais sem hora incluem o dia inteiro."""
    raw_value = request.query_params.get(name)
    if not raw_value:
        return None
    try:
        value = datetime.fromisoformat(raw_value)
    except ValueError as exc:
        raise ValidationError({name: "Informe uma data válida no formato AAAA-MM-DD."}) from exc
    # Uma data final sem hora (10 caracteres) é estendida até 23:59:59 para
    # que os chamados daquele dia também sejam contados.
    if end_of_day and len(raw_value) == 10:
        value = value.replace(hour=23, minute=59, second=59, microsecond=999999)
    # Datas sem fuso recebem o fuso configurado no projeto (TIME_ZONE).
    return timezone.make_aware(value) if timezone.is_naive(value) else value


def range_from(request):
    """Intervalo do dashboard: datas personalizadas (data_inicio/data_fim) ou periodo hoje, 7d, 30d, 90d, tudo."""
    now = timezone.now()
    custom_start = parse_date_param(request, "data_inicio")
    custom_end = parse_date_param(request, "data_fim", end_of_day=True)
    # Datas personalizadas têm prioridade; a que faltar é completada com
    # o início do histórico ou com o momento atual.
    if custom_start or custom_end:
        start = custom_start or timezone.make_aware(ALL_TIME_START)
        end = custom_end or now
    else:
        # Períodos pré-definidos; valores desconhecidos caem no padrão de 30 dias.
        period = request.query_params.get("periodo", "30d")
        end = now
        if period == "hoje":
            # "hoje" começa à meia-noite do horário local, não há 24 horas.
            start = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
        elif period == "tudo":
            start = timezone.make_aware(ALL_TIME_START)
        else:
            start = now - timedelta(days=PERIOD_DAYS.get(period, 30))
    if start > end:
        raise ValidationError({"periodo": "A data inicial não pode ser posterior à data final."})
    return start, end


def base(request):
    """Consulta base: chamados não excluídos e criados dentro do período solicitado."""
    start, end = range_from(request)
    return Ticket.objects.filter(deleted_at__isnull=True, created_at__range=(start, end))


def schema_object(view):
    """Decorador que documenta no OpenAPI que a view responde com um objeto JSON genérico."""
    return extend_schema(responses={200: OpenApiTypes.OBJECT})(view)


@schema_object
@api_view(["GET"])
@permission_classes([IsTechnician])
def summary(request):
    """Indicadores gerais do período.

    Retorna total de chamados, quantos estão abertos, em andamento (inclui
    aguardando) e concluídos, tempo médio de resolução em segundos, nota
    média de avaliação e taxa de resolução em porcentagem.
    """
    # Tempo de resolução de cada chamado, calculado no próprio banco.
    duration = ExpressionWrapper(F("resolved_at") - F("created_at"), output_field=DurationField())
    # Uma única consulta calcula todos os contadores usando filtros condicionais.
    stats = base(request).aggregate(total=Count("id"), opened=Count("id", filter=Q(status=Ticket.Status.OPEN)),
        in_progress=Count("id", filter=Q(status__in=[Ticket.Status.IN_PROGRESS, Ticket.Status.WAITING])),
        closed=Count("id", filter=Q(status__in=DONE)), average_resolution=Avg(duration, filter=Q(resolved_at__isnull=False)), average_rating=Avg("rating"))
    # Converte a média (timedelta) em segundos para facilitar o uso no frontend.
    average = stats.pop("average_resolution")
    stats["average_resolution_seconds"] = average.total_seconds() if average else None
    # Taxa de resolução = concluídos / total; evita divisão por zero.
    stats["resolution_rate"] = round(stats["closed"] * 100 / stats["total"], 2) if stats["total"] else 0
    return Response(stats)


def grouped(request, label):
    """Conta os chamados do período agrupados pelo campo `label` e retorna os 10 maiores."""
    return Response(list(base(request).values(label).annotate(total=Count("id")).order_by("-total")[:10]))


# Quantidade de chamados por setor (10 setores com mais chamados).
@schema_object
@api_view(["GET"])
@permission_classes([IsTechnician])
def by_sector(request): return grouped(request, "sector__name")


# Quantidade de chamados por categoria (10 categorias com mais chamados).
@schema_object
@api_view(["GET"])
@permission_classes([IsTechnician])
def by_category(request): return grouped(request, "category__name")


@schema_object
@api_view(["GET"])
@permission_classes([IsTechnician])
def by_technician(request):
    """Quantidade de chamados concluídos por técnico no período.

    Diferente dos demais indicadores, usa a data de resolução (resolved_at)
    em vez da data de criação, pois mede a produtividade de cada técnico.
    """
    start, end = range_from(request)
    rows = Ticket.objects.filter(
        deleted_at__isnull=True,
        resolved_at__range=(start, end),
        status__in=DONE,
        technician__isnull=False,
    ).values("technician__name").annotate(total=Count("id")).order_by("-total")
    return Response(list(rows))


@schema_object
@api_view(["GET"])
@permission_classes([IsTechnician])
def timeline(request):
    """Série diária de chamados abertos e resolvidos no período, para o gráfico de linha.

    Retorna uma lista ordenada por data no formato
    [{"date": "AAAA-MM-DD", "opened": N, "resolved": M}, ...].
    """
    start, end = range_from(request)
    active = Ticket.objects.filter(deleted_at__isnull=True)
    # Abertos são agrupados pelo dia de criação; resolvidos pelo dia de resolução.
    opened = active.filter(created_at__range=(start, end)).annotate(day=TruncDate("created_at")).values("day").annotate(opened=Count("id")).order_by("day")
    resolved = active.filter(resolved_at__range=(start, end), status__in=DONE).annotate(day=TruncDate("resolved_at")).values("day").annotate(resolved=Count("id")).order_by("day")
    # Junta as duas séries em um dicionário por dia, preenchendo com zero o
    # que faltar (um dia pode ter aberturas e nenhuma resolução, e vice-versa).
    data = {}
    for row in opened: data.setdefault(row["day"].isoformat(), {"opened": 0, "resolved": 0})["opened"] = row["opened"]
    for row in resolved: data.setdefault(row["day"].isoformat(), {"opened": 0, "resolved": 0})["resolved"] = row["resolved"]
    return Response([{"date": day, **values} for day, values in sorted(data.items())])


@extend_schema(responses={(200, "text/csv"): OpenApiTypes.BINARY})
@api_view(["GET"])
@permission_classes([IsTechnician])
def export_csv(request):
    """Exporta os chamados do período em um arquivo CSV para download."""
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    # Faz o navegador baixar o arquivo em vez de exibi-lo.
    response["Content-Disposition"] = 'attachment; filename="dashboard.csv"'
    # BOM UTF-8: faz o Excel reconhecer corretamente os acentos.
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["Número", "Título", "Status", "Urgência percebida", "Prioridade final", "Setor", "Categoria", "Tipo de equipamento", "Técnico", "Criado em", "Resolvido em"])
    # select_related carrega as relações em uma única consulta, evitando N+1.
    for t in base(request).select_related("sector", "category", "equipment_type", "technician"):
        writer.writerow([t.number, t.title, t.status, t.urgency_perceived, t.priority, t.sector.name, t.category.name, t.equipment_type.name if t.equipment_type else "", t.technician.name if t.technician else "", t.created_at.isoformat(), t.resolved_at.isoformat() if t.resolved_at else ""])
    return response
