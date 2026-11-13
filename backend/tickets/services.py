"""Regras de negócio do ciclo de vida (status) dos chamados.

Centraliza a máquina de estados do chamado: quais mudanças de status são
permitidas, quem pode executá-las e o que acontece em cada uma. Toda
mudança gera um registro imutável no histórico do chamado.
"""

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from core.exceptions import Conflict
from .models import Ticket, TicketHistory

# Máquina de estados: para cada status atual, os status para os quais o
# chamado pode ir. FECHADO e CANCELADO são finais (não há saída).
#   ABERTO -> EM_ATENDIMENTO ou CANCELADO
#   EM_ATENDIMENTO -> AGUARDANDO_USUARIO ou RESOLVIDO
#   AGUARDANDO_USUARIO -> EM_ATENDIMENTO
#   RESOLVIDO -> EM_ATENDIMENTO (reabertura) ou FECHADO
TRANSITIONS = {
    Ticket.Status.OPEN: {Ticket.Status.IN_PROGRESS, Ticket.Status.CANCELED},
    Ticket.Status.IN_PROGRESS: {Ticket.Status.WAITING, Ticket.Status.RESOLVED},
    Ticket.Status.WAITING: {Ticket.Status.IN_PROGRESS},
    Ticket.Status.RESOLVED: {Ticket.Status.IN_PROGRESS, Ticket.Status.CLOSED},
    Ticket.Status.CLOSED: set(),
    Ticket.Status.CANCELED: set(),
}


def is_technician(user):
    """Indica se o usuário atende chamados (técnico, administrador ou superusuário)."""
    return user.is_superuser or user.role in ("TECNICO", "ADMIN")


@transaction.atomic
def transition(ticket, new_status, user, solution=""):
    """Muda o status de um chamado, validando a transição e a permissão do usuário.

    Parâmetros:
    - ticket: chamado a ser alterado;
    - new_status: status de destino;
    - user: usuário que executa a ação;
    - solution: texto da solução, obrigatório ao resolver.

    Lança Conflict (HTTP 409) se a transição não existir ou não for permitida
    ao perfil do usuário, e ValidationError (HTTP 400) se faltar a solução.
    Retorna o chamado atualizado.
    """
    # Trava a linha do chamado durante a transação para que duas mudanças de
    # status simultâneas não se sobreponham.
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    previous = ticket.status
    # 1) A transição precisa existir na máquina de estados.
    if new_status not in TRANSITIONS.get(previous, set()):
        raise Conflict({"status": "Transição de status inválida."})

    # 2) O usuário precisa ter permissão para essa transição específica.
    # O solicitante pode: cancelar o chamado ainda aberto, reabrir um chamado
    # resolvido (se a solução não funcionou) e responder quando o técnico
    # estiver aguardando por ele.
    requester = user.id == ticket.requester_id
    requester_transition = requester and (
        (previous == Ticket.Status.OPEN and new_status == Ticket.Status.CANCELED)
        or (previous == Ticket.Status.RESOLVED and new_status == Ticket.Status.IN_PROGRESS)
        or (previous == Ticket.Status.WAITING and new_status == Ticket.Status.IN_PROGRESS)
    )
    # Técnicos e administradores podem executar todas as transições da máquina de estados.
    technician_transition = is_technician(user) and (
        (previous == Ticket.Status.OPEN and new_status in (Ticket.Status.IN_PROGRESS, Ticket.Status.CANCELED))
        or (previous == Ticket.Status.IN_PROGRESS and new_status in (Ticket.Status.WAITING, Ticket.Status.RESOLVED))
        or (previous == Ticket.Status.WAITING and new_status == Ticket.Status.IN_PROGRESS)
        or (previous == Ticket.Status.RESOLVED and new_status in (Ticket.Status.IN_PROGRESS, Ticket.Status.CLOSED))
    )
    if not (requester_transition or technician_transition):
        raise Conflict({"status": "Seu perfil não pode realizar esta transição de status."})

    # 3) Efeitos colaterais de cada transição.
    if new_status == Ticket.Status.RESOLVED:
        # Resolver exige descrever a solução e marca a data de resolução,
        # usada no cálculo do tempo médio de atendimento.
        if not solution.strip():
            raise ValidationError({"solution": "A solução é obrigatória para resolver o chamado."})
        ticket.solution = solution.strip()
        ticket.resolved_at = timezone.now()
    elif previous == Ticket.Status.RESOLVED and new_status == Ticket.Status.IN_PROGRESS:
        # Reabertura: o chamado deixa de contar como resolvido.
        ticket.resolved_at = None

    ticket.status = new_status
    ticket.save()
    # 4) Registra a mudança no histórico imutável do chamado.
    TicketHistory.objects.create(ticket=ticket, previous_status=previous, new_status=new_status, changed_by=user)
    return ticket
