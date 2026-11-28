"""Modelos de dados do app tickets (chamados de TI).

Define o chamado em si, suas categorias, os comentários trocados entre
solicitante e técnico, os anexos enviados e o histórico imutável de
mudanças de status.
"""

import uuid
from pathlib import Path

from django.conf import settings
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models


def attachment_path(instance, filename):
    """Define onde o anexo é gravado: attachments/<id do chamado>/<uuid>.<extensão>.

    O nome original é substituído por um UUID para evitar colisões, nomes
    maliciosos (ex.: "../") e a exposição de dados no nome do arquivo.
    O nome original continua guardado no campo original_name.
    """
    return f"attachments/{instance.ticket_id}/{uuid.uuid4()}{Path(filename).suffix.lower()}"


class Category(models.Model):
    """Categoria do problema relatado no chamado (ex.: rede, impressora, sistema)."""

    name = models.CharField("nome", max_length=120, unique=True)
    # Categorias desativadas deixam de aparecer para novos chamados, mas
    # continuam ligadas aos chamados antigos.
    active = models.BooleanField("ativa", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Lista as categorias em ordem alfabética."""

        ordering = ["name"]

    def __str__(self):
        """Representa a categoria pelo nome."""
        return self.name


class Ticket(models.Model):
    """Chamado de suporte de TI aberto por um colaborador.

    O ciclo de vida (status) é controlado por tickets/services.py. Chamados
    nunca são apagados do banco: a exclusão é lógica, preenchendo deleted_at.
    """

    class Status(models.TextChoices):
        """Situações possíveis do chamado ao longo do atendimento."""

        OPEN = "ABERTO", "Aberto"
        IN_PROGRESS = "EM_ATENDIMENTO", "Em atendimento"
        WAITING = "AGUARDANDO_USUARIO", "Aguardando usuário"
        RESOLVED = "RESOLVIDO", "Resolvido"
        CLOSED = "FECHADO", "Fechado"
        CANCELED = "CANCELADO", "Cancelado"

    class Priority(models.TextChoices):
        """Níveis de prioridade, usados tanto na urgência percebida quanto na prioridade final."""

        LOW = "BAIXA", "Baixa"
        MEDIUM = "MEDIA", "Média"
        HIGH = "ALTA", "Alta"
        CRITICAL = "CRITICA", "Crítica"

    # Número legível do chamado (ex.: CH-2026-000042), gerado no save().
    # Aceita nulo porque só pode ser montado depois que o banco gera o ID.
    number = models.CharField("número", max_length=20, unique=True, null=True, blank=True)
    title = models.CharField("título", max_length=180)
    description = models.TextField("descrição")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    # Urgência informada pelo solicitante, conforme a percepção dele.
    urgency_perceived = models.CharField("urgência percebida", max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    # Prioridade definida pela equipe técnica após a triagem. É independente
    # da urgência percebida (padrão MEDIA) e só técnicos/administradores
    # podem alterá-la.
    priority = models.CharField("prioridade final", max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    # PROTECT nas chaves estrangeiras impede apagar usuários, setores ou
    # categorias que possuam chamados, preservando o histórico.
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requested_tickets")
    # Técnico responsável; vazio enquanto o chamado não for assumido.
    technician = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="assigned_tickets")
    # Setor do solicitante gravado na abertura; não muda se o usuário trocar de setor depois.
    sector = models.ForeignKey("organization.Sector", on_delete=models.PROTECT, related_name="tickets")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="tickets")
    equipment_type = models.ForeignKey("organization.EquipmentType", on_delete=models.PROTECT, null=True, blank=True, related_name="tickets")
    # Descrição da solução, obrigatória ao marcar o chamado como resolvido.
    solution = models.TextField("solução", blank=True)
    # Nota de 1 a 5 dada pelo solicitante após a resolução.
    rating = models.PositiveSmallIntegerField("avaliação", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # Momento da resolução; base do cálculo de tempo médio no dashboard.
    resolved_at = models.DateTimeField(null=True, blank=True)
    # Exclusão lógica: quando preenchido, o chamado é ignorado nas listagens e no dashboard.
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        """Ordenação, índices de desempenho e restrições de integridade no banco."""

        ordering = ["-created_at"]
        # Índices nos campos mais usados em filtros e nas agregações do dashboard.
        indexes = [models.Index(fields=["status"]), models.Index(fields=["sector", "created_at"]), models.Index(fields=["technician", "resolved_at"]), models.Index(fields=["created_at"])]
        # Restrições verificadas pelo próprio PostgreSQL, que protegem os dados
        # mesmo que alguém grave diretamente no banco sem passar pela API.
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=["ABERTO", "EM_ATENDIMENTO", "AGUARDANDO_USUARIO", "RESOLVIDO", "FECHADO", "CANCELADO"]), name="tickets_ticket_valid_status"),
            models.CheckConstraint(condition=models.Q(urgency_perceived__in=["BAIXA", "MEDIA", "ALTA", "CRITICA"]), name="tickets_ticket_valid_urgency"),
            models.CheckConstraint(condition=models.Q(priority__in=["BAIXA", "MEDIA", "ALTA", "CRITICA"]), name="tickets_ticket_valid_priority"),
            models.CheckConstraint(condition=models.Q(rating__isnull=True) | models.Q(rating__range=(1, 5)), name="tickets_ticket_valid_rating"),
            # Todo chamado RESOLVIDO ou FECHADO precisa ter data de resolução.
            models.CheckConstraint(condition=~models.Q(status__in=["RESOLVIDO", "FECHADO"]) | models.Q(resolved_at__isnull=False), name="tickets_ticket_resolved_has_date"),
        ]

    def save(self, *args, **kwargs):
        """Salva o chamado e, na criação, gera o número no formato CH-<ano>-<ID com 6 dígitos>.

        O número depende do ID gerado pelo banco, por isso é calculado depois
        do primeiro INSERT e gravado com um UPDATE direto (sem chamar save de novo).
        """
        creating = self._state.adding
        super().save(*args, **kwargs)
        if creating and not self.number:
            self.number = f"CH-{self.created_at.year}-{self.pk:06d}"
            type(self).objects.filter(pk=self.pk).update(number=self.number)

    def delete(self, *args, **kwargs):
        """Bloqueia a exclusão física; use a exclusão lógica (deleted_at)."""
        raise ValueError("Chamados não podem ser excluídos fisicamente.")


class Comment(models.Model):
    """Mensagem trocada no chamado entre solicitante e equipe técnica."""

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="comments")
    text = models.TextField("texto")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Exibe os comentários em ordem cronológica, como em uma conversa."""

        ordering = ["created_at"]


class Attachment(models.Model):
    """Arquivo anexado a um chamado (imagem PNG/JPG ou PDF).

    O conteúdo real do arquivo é validado no AttachmentSerializer; aqui o
    validador de extensão funciona como uma segunda barreira.
    """

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="attachments")
    uploader = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="attachments")
    file = models.FileField(upload_to=attachment_path, validators=[FileExtensionValidator(["png", "jpg", "jpeg", "pdf"])])
    # Tipo MIME detectado pelo conteúdo do arquivo, usado no download.
    mime_type = models.CharField(max_length=100)
    size_bytes = models.PositiveIntegerField()
    # Nome do arquivo como foi enviado, exibido ao usuário e usado no download.
    original_name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)


class TicketHistory(models.Model):
    """Registro imutável de cada mudança de status (ou evento) de um chamado.

    Permite reconstruir toda a linha do tempo do atendimento. Depois de
    criado, não pode ser alterado nem excluído.
    """

    # PROTECT: o histórico impede que o chamado seja apagado do banco.
    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="history")
    # Vazio no primeiro registro (criação do chamado), pois não há status anterior.
    previous_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="ticket_changes")
    # Informações extras do evento (ex.: técnico atribuído, prioridade alterada).
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Ordena o histórico do evento mais antigo para o mais recente."""

        ordering = ["created_at"]

    def save(self, *args, **kwargs):
        """Permite apenas a inserção; registros existentes não podem ser alterados."""
        if self.pk:
            raise ValueError("O histórico é imutável.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """Impede a exclusão de registros do histórico."""
        raise ValueError("O histórico é imutável.")


class DuplicateLink(models.Model):
    """Confirmação, feita por um técnico, de que um chamado duplica outro.

    Cada registro é uma ligação (aresta) entre dois chamados. Os grupos de
    duplicados são os conjuntos de chamados conectados por essas ligações,
    calculados com Union-Find em tickets/algorithms.py. A API não edita nem
    apaga ligações, preservando o registro das confirmações.
    """

    # Chamado principal (o da URL em /tickets/<id>/confirm-duplicate/).
    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="duplicate_links_as_main")
    # Chamado confirmado como duplicado do principal.
    duplicate = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="duplicate_links_as_duplicate")
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="confirmed_duplicates")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Ordem cronológica e restrições de integridade verificadas pelo PostgreSQL."""

        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["ticket", "duplicate"], name="tickets_duplicate_link_unique"),
            # Um chamado não pode ser duplicado dele mesmo.
            models.CheckConstraint(condition=~models.Q(ticket=models.F("duplicate")), name="tickets_duplicate_link_distinct"),
        ]
