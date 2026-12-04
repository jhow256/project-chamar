"""Notificações por e-mail dos eventos de um chamado.

Avisa as pessoas envolvidas quando algo muda no atendimento:
- abertura: o solicitante recebe a confirmação com o número do chamado;
- atribuição: o solicitante fica sabendo qual técnico assumiu;
- mudança de status: o solicitante e o técnico responsável são avisados;
- comentário: a outra parte da conversa recebe o texto.

Regras gerais:
- quem executou a ação não recebe aviso sobre ela mesma;
- usuários inativos ou anonimizados (LGPD) nunca recebem e-mail;
- o envio acontece só depois do COMMIT da transação (transaction.on_commit),
  para não avisar sobre uma mudança que acabou sendo desfeita;
- falhas de envio não interrompem o atendimento (fail_silently=True);
- a função pode ser desligada com NOTIFICATIONS_ENABLED=0.

O transporte é definido por EMAIL_BACKEND: no ambiente acadêmico o padrão é
o console (as mensagens aparecem em "docker compose logs backend").
"""

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction

logger = logging.getLogger(__name__)


def ticket_link(ticket):
    """Endereço da página do chamado no frontend, incluído no corpo do e-mail."""
    return f"{settings.FRONTEND_URL.rstrip('/')}/chamados/{ticket.pk}"


def recipients(users, actor=None):
    """Monta a lista de e-mails, sem repetições, descartando quem não deve receber aviso.

    Ficam de fora: valores vazios, o próprio autor da ação, usuários inativos
    e usuários anonimizados.
    """
    emails = []
    for user in users:
        if user is None or (actor is not None and user.pk == actor.pk):
            continue
        if not user.is_active or user.anonymized_at is not None or not user.email:
            continue
        if user.email not in emails:
            emails.append(user.email)
    return emails


def send(subject, body, users, actor=None):
    """Agenda o envio do e-mail para depois do commit da transação atual.

    Retorna a lista de destinatários (útil nos testes e nos logs).
    """
    if not settings.NOTIFICATIONS_ENABLED:
        return []
    to = recipients(users, actor)
    if not to:
        return []

    def deliver():
        sent = send_mail(f"[Chamar] {subject}", body, settings.DEFAULT_FROM_EMAIL, to, fail_silently=True)
        if not sent:
            logger.warning("Falha ao enviar notificação: %s", subject)

    transaction.on_commit(deliver)
    return to


def notify_created(ticket):
    """Confirma ao solicitante que o chamado foi registrado."""
    body = (
        f"Olá, {ticket.requester.name}.\n\n"
        f"Seu chamado {ticket.number} - \"{ticket.title}\" foi registrado e está na fila de atendimento.\n"
        f"Acompanhe pelo endereço: {ticket_link(ticket)}\n"
    )
    return send(f"Chamado {ticket.number} registrado", body, [ticket.requester])


def notify_assignment(ticket, actor):
    """Avisa o solicitante que um técnico assumiu o chamado."""
    body = (
        f"O chamado {ticket.number} - \"{ticket.title}\" foi assumido por {ticket.technician.name}.\n"
        f"Acompanhe pelo endereço: {ticket_link(ticket)}\n"
    )
    return send(f"Chamado {ticket.number} em atendimento", body, [ticket.requester], actor)


def notify_status_change(ticket, previous, new, actor):
    """Avisa o solicitante e o técnico responsável sobre a mudança de status."""
    from .models import Ticket

    previous_label = Ticket.Status(previous).label if previous else "-"
    new_label = Ticket.Status(new).label
    lines = [
        f"O chamado {ticket.number} - \"{ticket.title}\" mudou de status.",
        f"Status anterior: {previous_label}",
        f"Status atual: {new_label}",
    ]
    if new == Ticket.Status.RESOLVED and ticket.solution:
        lines.append(f"\nSolução registrada:\n{ticket.solution}")
        lines.append("\nSe o problema continuar, você pode reabrir o chamado pelo sistema.")
    if new == Ticket.Status.WAITING:
        lines.append("\nA equipe técnica aguarda o seu retorno. Responda pelo próprio chamado.")
    lines.append(f"\nAcompanhe pelo endereço: {ticket_link(ticket)}")
    return send(f"Chamado {ticket.number}: {new_label}", "\n".join(lines) + "\n", [ticket.requester, ticket.technician], actor)


def notify_comment(ticket, comment):
    """Envia o comentário para a outra parte da conversa (solicitante ou técnico)."""
    body = (
        f"{comment.author.name} comentou no chamado {ticket.number} - \"{ticket.title}\":\n\n"
        f"{comment.text}\n\n"
        f"Responda pelo endereço: {ticket_link(ticket)}\n"
    )
    return send(f"Novo comentário no chamado {ticket.number}", body, [ticket.requester, ticket.technician], comment.author)
