"""Comando de gerenciamento que fecha automaticamente chamados resolvidos.

Uso: python manage.py close_resolved [--days N]

Um chamado RESOLVIDO há pelo menos N dias (padrão 5) e sem comentários
nesse intervalo é considerado aceito pelo solicitante e passa para FECHADO.
Pode ser agendado (por exemplo, via cron) para rodar periodicamente.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from tickets.models import Ticket, TicketHistory
from tickets.notifications import notify_status_change


class Command(BaseCommand):
    """Fecha chamados resolvidos que ficaram sem interação durante o prazo definido."""

    help = "Fecha chamados resolvidos sem interação recente (padrão: 5 dias)."

    def add_arguments(self, parser):
        """Define o parâmetro opcional --days (prazo em dias corridos)."""
        parser.add_argument(
            "--days",
            type=int,
            default=5,
            help="Quantidade de dias corridos sem interação antes do fechamento.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        """Seleciona os chamados elegíveis, fecha cada um e registra no histórico.

        Tudo roda em uma única transação: se algo falhar, nenhum chamado é alterado.
        """
        days = options["days"]
        if days < 1:
            raise CommandError("O prazo deve ser de pelo menos 1 dia.")

        # Data limite: chamados resolvidos antes dela já cumpriram o prazo.
        cutoff = timezone.now() - timedelta(days=days)
        # Elegíveis: RESOLVIDOS, não excluídos, resolvidos antes do limite e sem
        # comentários posteriores ao limite. A seleção é feita em duas etapas
        # porque o PostgreSQL não aceita FOR UPDATE junto com DISTINCT nem do
        # lado opcional de um LEFT JOIN (o técnico pode ser nulo):
        # 1) uma subconsulta escolhe os IDs elegíveis;
        # 2) select_for_update(of=("self",)) trava só as linhas da tabela de
        #    chamados, para que ninguém as altere durante o fechamento.
        eligible = (
            Ticket.objects.filter(
                status=Ticket.Status.RESOLVED,
                deleted_at__isnull=True,
                resolved_at__lte=cutoff,
            )
            .exclude(comments__created_at__gt=cutoff)
            .values("pk")
        )
        tickets = (
            Ticket.objects.select_for_update(of=("self",))
            .filter(pk__in=eligible)
            .select_related("technician", "requester")
            .order_by("pk")
        )

        closed = 0
        for ticket in tickets:
            # O histórico exige um usuário responsável: usa o técnico do
            # chamado ou, na falta dele, o solicitante.
            actor = ticket.technician or ticket.requester
            previous = ticket.status
            ticket.status = Ticket.Status.CLOSED
            ticket.save(update_fields=["status", "updated_at"])
            # Marca no histórico que o fechamento foi automático.
            TicketHistory.objects.create(
                ticket=ticket,
                previous_status=previous,
                new_status=Ticket.Status.CLOSED,
                changed_by=actor,
                details={"automatico": True, "dias_sem_interacao": days},
            )
            # Avisa solicitante e técnico; sem "autor", ninguém fica de fora do aviso.
            notify_status_change(ticket, previous, Ticket.Status.CLOSED, None)
            closed += 1

        self.stdout.write(
            self.style.SUCCESS(f"Fechamento automático concluído: {closed} chamado(s).")
        )
