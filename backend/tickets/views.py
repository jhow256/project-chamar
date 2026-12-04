"""Endpoints da API de chamados, categorias e download de anexos.

Regras gerais de visibilidade:
- colaboradores só enxergam os chamados que eles mesmos abriram;
- técnicos e administradores enxergam todos os chamados;
- chamados excluídos logicamente ficam ocultos, exceto nas ações de
  exclusão e restauração.
Toda ação relevante gera registro no histórico do chamado e na auditoria.
As rotas de triagem (fila de prioridade e duplicidade) usam as estruturas
de dados de tickets/algorithms.py e são restritas a técnicos e administradores.
"""

from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from audit.services import audit
from core.exceptions import Conflict
from core.permissions import IsTechnician
from .algorithms import FINISHED_STATUSES, TicketPriorityQueue, find_duplicate_candidates
from .filters import TicketFilter
from .models import Attachment, Category, Comment, Ticket, TicketHistory
from .notifications import notify_assignment, notify_comment, notify_created
from .serializers import AttachmentSerializer, CategorySerializer, CommentSerializer, ConfirmDuplicateSerializer, HistorySerializer, TicketSerializer
from .services import is_technician, load_duplicate_groups, register_duplicate, transition

# Quantidade de chamados ativos mais recentes comparados na busca por possíveis duplicados.
DUPLICATE_POOL_SIZE = 200


def query_number(request, name, default, minimum, maximum, cast=int):
    """Lê um parâmetro numérico da query string e valida o intervalo permitido.

    Parâmetro ausente usa o valor padrão; valor inválido ou fora do intervalo
    gera HTTP 400 com a mensagem no nome do parâmetro.
    """
    raw = request.query_params.get(name)
    if raw in (None, ""):
        return default
    try:
        value = cast(raw)
    except ValueError:
        value = None
    if value is None or not minimum <= value <= maximum:
        raise ValidationError({name: f"Informe um valor entre {minimum} e {maximum}."})
    return value


class CategoryViewSet(viewsets.ModelViewSet):
    """CRUD de categorias de chamado (rota /api/v1/categories/).

    Leitura liberada a qualquer usuário logado; criação e edição apenas para
    técnicos e administradores. Não há exclusão: categorias são desativadas.
    """

    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        """Libera leitura para todos os usuários logados e escrita para técnicos/admins."""
        return [IsAuthenticated()] if self.action in ("list", "retrieve") else [IsTechnician()]

    def perform_create(self, serializer):
        """Cria a categoria e registra na auditoria."""
        category = serializer.save()
        audit(self.request, "CATEGORY_CREATED", f"category:{category.pk}")

    def perform_update(self, serializer):
        """Atualiza a categoria e audita os campos alterados."""
        category = serializer.save()
        audit(self.request, "CATEGORY_UPDATED", f"category:{category.pk}", {"campos": sorted(serializer.validated_data)})


class TicketViewSet(viewsets.ModelViewSet):
    """Gestão completa dos chamados (rota /api/v1/tickets/).

    Além do CRUD (sem DELETE físico), oferece ações extras em
    /tickets/<id>/<ação>/: assign, status, resolve, delete (lógico), restore,
    rate, comments, attachments, history e confirm-duplicate; e, na coleção,
    /tickets/priority-queue/, /tickets/duplicate-candidates/ e
    /tickets/duplicate-groups/.
    """

    serializer_class = TicketSerializer
    filterset_class = TicketFilter
    search_fields = ["number", "title", "description"]
    ordering_fields = ["created_at", "updated_at", "urgency_perceived", "priority", "status"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        """Define quais chamados o usuário pode ver, conforme o perfil e a ação."""
        # select_related carrega as relações em uma só consulta (evita N+1).
        qs = Ticket.objects.select_related("requester", "technician", "sector", "category", "equipment_type")
        # Durante a geração do schema OpenAPI não há usuário real na requisição.
        if getattr(self, "swagger_fake_view", False):
            return qs.none()
        user = self.request.user
        privileged = is_technician(user)
        # Excluir e restaurar precisam encontrar também os chamados já excluídos.
        if self.action in ("delete", "restore"):
            return qs if privileged else qs.filter(requester=user)
        # Lixeira: com ?excluidos=1, técnicos e administradores listam apenas os
        # chamados excluídos logicamente, para poder restaurá-los.
        if self.action == "list" and privileged and self.request.query_params.get("excluidos") in ("1", "true"):
            return qs.filter(deleted_at__isnull=False)
        # Nas demais ações, chamados excluídos logicamente ficam ocultos.
        qs = qs.filter(deleted_at__isnull=True)
        return qs if privileged else qs.filter(requester=user)

    @transaction.atomic
    def perform_create(self, serializer):
        """Abre um chamado em nome do usuário logado.

        O solicitante e o setor vêm do próprio usuário (não do corpo da
        requisição), o que impede abrir chamados em nome de outra pessoa.
        Também cria o primeiro registro do histórico (status ABERTO).
        """
        if not self.request.user.sector_id:
            raise ValidationError({"sector": "Seu usuário precisa estar vinculado a um setor."})
        ticket = serializer.save(requester=self.request.user, sector=self.request.user.sector)
        TicketHistory.objects.create(ticket=ticket, previous_status="", new_status=Ticket.Status.OPEN, changed_by=self.request.user, details={"urgencia_percebida": ticket.urgency_perceived, "prioridade_final": ticket.priority})
        audit(self.request, "TICKET_CREATED", f"ticket:{ticket.pk}")
        # O número do chamado é gerado no save(); recarrega para usá-lo no e-mail.
        ticket.refresh_from_db(fields=["number"])
        notify_created(ticket)

    @extend_schema(parameters=[OpenApiParameter("excluidos", OpenApiTypes.BOOL, description="Somente técnicos/administradores: lista apenas os chamados excluídos logicamente (lixeira).")])
    def list(self, request, *args, **kwargs):
        """Lista paginada dos chamados visíveis ao usuário, com filtros, busca e ordenação."""
        return super().list(request, *args, **kwargs)

    @transaction.atomic
    def perform_update(self, serializer):
        """Edita dados do chamado respeitando as regras de cada perfil.

        - O colaborador só edita enquanto o chamado está ABERTO (antes do atendimento).
        - Apenas título, descrição, urgência, categoria e tipo de equipamento
          são editáveis; técnicos e administradores também podem alterar a prioridade.
        Alterações de classificação ficam registradas no histórico com os valores antigo e novo.
        """
        user = self.request.user
        privileged = is_technician(user)
        if not privileged and serializer.instance.status != Ticket.Status.OPEN:
            raise Conflict({"status": "O colaborador só pode editar chamados abertos."})
        # Lista de campos que o perfil pode alterar; qualquer outro é recusado.
        allowed = {"title", "description", "urgency_perceived", "category", "equipment_type"}
        if privileged:
            allowed.add("priority")
        forbidden = set(serializer.validated_data) - allowed
        if forbidden:
            raise PermissionDenied("Há campos que seu perfil não pode alterar.")
        # Guarda os valores anteriores dos campos rastreados para comparar após salvar.
        tracked = ("urgency_perceived", "priority", "category_id", "equipment_type_id")
        before = {field: getattr(serializer.instance, field) for field in tracked}
        ticket = serializer.save()
        changed = {}
        # Nomes em português usados nos detalhes do histórico.
        labels = {"urgency_perceived": "urgencia_percebida", "priority": "prioridade", "category_id": "categoria", "equipment_type_id": "tipo_equipamento"}
        for field in tracked:
            current = getattr(ticket, field)
            if before[field] != current:
                changed[labels[field]] = {"anterior": before[field], "novo": current}
        # O status não muda; o registro documenta apenas a reclassificação.
        if changed:
            TicketHistory.objects.create(ticket=ticket, previous_status=ticket.status, new_status=ticket.status, changed_by=user, details={"campos_alterados": changed})
        audit(self.request, "TICKET_UPDATED", f"ticket:{ticket.pk}", {"campos": sorted(serializer.validated_data)})

    @action(detail=True, methods=["post"], permission_classes=[IsTechnician])
    @transaction.atomic
    def assign(self, request, pk=None):
        """O técnico logado assume o chamado.

        Não é permitido em chamados finalizados. Se o chamado ainda estiver
        ABERTO, ele passa automaticamente para EM_ATENDIMENTO.
        """
        ticket = self.get_object()
        if ticket.status in (Ticket.Status.RESOLVED, Ticket.Status.CLOSED, Ticket.Status.CANCELED):
            raise Conflict({"status": "Não é possível atribuir um chamado finalizado."})
        previous_id = ticket.technician_id
        ticket.technician = request.user
        ticket.save(update_fields=["technician", "updated_at"])
        # Registra no histórico quem era o técnico anterior e quem assumiu.
        TicketHistory.objects.create(ticket=ticket, previous_status=ticket.status, new_status=ticket.status, changed_by=request.user, details={"atribuicao": {"anterior": str(previous_id) if previous_id else None, "novo": str(request.user.id)}})
        notify_assignment(ticket, request.user)
        if ticket.status == Ticket.Status.OPEN:
            ticket = transition(ticket, Ticket.Status.IN_PROGRESS, request.user)
        audit(request, "TICKET_ASSIGNED", f"ticket:{ticket.pk}")
        return Response(self.get_serializer(ticket).data)

    @action(detail=True, methods=["post"])
    def status(self, request, pk=None):
        """Muda o status do chamado; as regras de transição ficam em services.transition."""
        ticket = transition(self.get_object(), request.data.get("status"), request.user, request.data.get("solution", ""))
        audit(request, "TICKET_STATUS_CHANGED", f"ticket:{ticket.pk}", {"status": ticket.status})
        return Response(self.get_serializer(ticket).data)

    @action(detail=True, methods=["post"], permission_classes=[IsTechnician])
    def resolve(self, request, pk=None):
        """Atalho para resolver o chamado, exigindo o texto da solução."""
        ticket = transition(self.get_object(), Ticket.Status.RESOLVED, request.user, request.data.get("solution", ""))
        audit(request, "TICKET_RESOLVED", f"ticket:{ticket.pk}")
        return Response(self.get_serializer(ticket).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def delete(self, request, pk=None):
        """Exclusão lógica do chamado: preenche deleted_at em vez de apagar o registro.

        Restrita a técnicos e administradores. O chamado some das listagens e
        do dashboard, mas pode ser restaurado.
        """
        # Trava a linha para evitar exclusão/restauração simultâneas.
        ticket = Ticket.objects.select_for_update().get(pk=self.get_object().pk)
        if not is_technician(request.user):
            raise PermissionDenied("Somente técnicos e administradores podem excluir chamados.")
        if ticket.deleted_at:
            raise Conflict({"deleted_at": "O chamado já está excluído."})
        ticket.deleted_at = timezone.now()
        ticket.save(update_fields=["deleted_at", "updated_at"])
        TicketHistory.objects.create(ticket=ticket, previous_status=ticket.status, new_status=ticket.status, changed_by=request.user, details={"exclusao_logica": True})
        audit(request, "TICKET_DELETED", f"ticket:{ticket.pk}")
        return Response(self.get_serializer(ticket).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def restore(self, request, pk=None):
        """Restaura um chamado excluído logicamente (limpa deleted_at). Restrita a técnicos e admins."""
        ticket = Ticket.objects.select_for_update().get(pk=self.get_object().pk)
        if not is_technician(request.user):
            raise PermissionDenied("Somente técnicos e administradores podem restaurar chamados.")
        if not ticket.deleted_at:
            raise Conflict({"deleted_at": "O chamado não está excluído."})
        ticket.deleted_at = None
        ticket.save(update_fields=["deleted_at", "updated_at"])
        TicketHistory.objects.create(ticket=ticket, previous_status=ticket.status, new_status=ticket.status, changed_by=request.user, details={"restauracao": True})
        audit(request, "TICKET_RESTORED", f"ticket:{ticket.pk}")
        return Response(self.get_serializer(ticket).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def rate(self, request, pk=None):
        """Registra a avaliação (nota de 1 a 5) do atendimento.

        Somente o solicitante pode avaliar, apenas chamados RESOLVIDOS ou
        FECHADOS e uma única vez (a nota não pode ser alterada depois).
        """
        ticket = Ticket.objects.select_for_update().get(pk=self.get_object().pk)
        if ticket.requester_id != request.user.id or ticket.status not in (Ticket.Status.RESOLVED, Ticket.Status.CLOSED):
            raise PermissionDenied("Somente o solicitante pode avaliar um chamado resolvido ou fechado.")
        if ticket.rating is not None:
            raise Conflict({"rating": "Este chamado já foi avaliado e a avaliação não pode ser alterada."})
        # Valores ausentes ou não numéricos viram 0 e caem na validação abaixo.
        try:
            rating = int(request.data.get("rating"))
        except (TypeError, ValueError):
            rating = 0
        if rating not in range(1, 6):
            raise ValidationError({"rating": "A avaliação deve ser de 1 a 5."})
        ticket.rating = rating
        ticket.save(update_fields=["rating", "updated_at"])
        TicketHistory.objects.create(ticket=ticket, previous_status=ticket.status, new_status=ticket.status, changed_by=request.user, details={"avaliacao": rating})
        audit(request, "TICKET_RATED", f"ticket:{ticket.pk}", {"rating": rating})
        return Response(self.get_serializer(ticket).data)

    @action(detail=True, methods=["get", "post"])
    def comments(self, request, pk=None):
        """Lista (GET) ou adiciona (POST) comentários do chamado.

        Não aceita comentários em chamados FECHADOS ou CANCELADOS. Quando o
        chamado aguarda o usuário e o próprio solicitante responde, o
        chamado volta automaticamente para EM_ATENDIMENTO.
        """
        ticket = self.get_object()
        if request.method == "GET":
            return Response(CommentSerializer(ticket.comments.select_related("author"), many=True).data)
        if ticket.status in (Ticket.Status.CLOSED, Ticket.Status.CANCELED):
            raise Conflict({"status": "Não é possível adicionar comentários a um chamado fechado ou cancelado."})
        serializer = CommentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = serializer.save(ticket=ticket, author=request.user)
        notify_comment(ticket, comment)
        if ticket.status == Ticket.Status.WAITING and ticket.requester_id == request.user.id:
            transition(ticket, Ticket.Status.IN_PROGRESS, request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get", "post"])
    def attachments(self, request, pk=None):
        """Lista (GET) ou envia (POST) anexos do chamado.

        O arquivo é validado no AttachmentSerializer. O tipo MIME gravado é o
        detectado pelo conteúdo, e não o informado pelo navegador.
        """
        ticket = self.get_object()
        if request.method == "GET":
            return Response(AttachmentSerializer(ticket.attachments.all(), many=True, context={"request": request}).data)
        if ticket.status in (Ticket.Status.CLOSED, Ticket.Status.CANCELED):
            raise Conflict({"status": "Não é possível adicionar anexos a um chamado fechado ou cancelado."})
        serializer = AttachmentSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        file = serializer.validated_data["file"]
        detected_mime = serializer.validated_data["detected_mime_type"]
        attachment = serializer.save(ticket=ticket, uploader=request.user, original_name=file.name, mime_type=detected_mime, size_bytes=file.size)
        TicketHistory.objects.create(ticket=ticket, previous_status=ticket.status, new_status=ticket.status, changed_by=request.user, details={"anexo": {"id": attachment.pk, "mime": detected_mime}})
        audit(request, "ATTACHMENT_UPLOADED", f"attachment:{attachment.pk}")
        return Response(AttachmentSerializer(attachment, context={"request": request}).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        """Retorna a linha do tempo (histórico) do chamado."""
        history = self.get_object().history.select_related("changed_by")
        return Response(HistorySerializer(history, many=True).data)

    @extend_schema(
        parameters=[OpenApiParameter("limit", OpenApiTypes.INT, description="Quantidade de chamados retornados (1 a 50, padrão 10).")],
        responses=OpenApiTypes.OBJECT,
        filters=False,
    )
    @action(detail=False, methods=["get"], url_path="priority-queue", permission_classes=[IsTechnician])
    def priority_queue(self, request):
        """Fila de atendimento montada com heap (TicketPriorityQueue).

        Chamados que ainda precisam de atendimento vêm primeiro, ordenados pela
        prioridade final (Crítica, Alta, Média, Baixa) e, no empate, do mais
        recente para o mais antigo. Resolvidos, fechados e cancelados ficam no
        fim. Cada item traz queue_position, a posição do chamado na fila, e
        count informa quantos chamados a fila tem no total.
        """
        limit = query_number(request, "limit", default=10, minimum=1, maximum=50)
        queryset = self.get_queryset()
        queue = TicketPriorityQueue.from_rows(queryset.values_list("id", "priority", "status", "created_at"))
        total = len(queue)
        ordered_ids = queue.take(limit)
        tickets = queryset.in_bulk(ordered_ids)
        results = []
        for position, ticket_id in enumerate(ordered_ids, start=1):
            item = self.get_serializer(tickets[ticket_id]).data
            item["queue_position"] = position
            results.append(item)
        return Response({"count": total, "results": results})

    @extend_schema(
        parameters=[
            OpenApiParameter("limit", OpenApiTypes.INT, description="Quantidade de pares retornados (1 a 50, padrão 10)."),
            OpenApiParameter("min_score", OpenApiTypes.FLOAT, description="Semelhança mínima, de 0.1 a 1 (padrão 0.3)."),
        ],
        responses=OpenApiTypes.OBJECT,
        filters=False,
    )
    @action(detail=False, methods=["get"], url_path="duplicate-candidates", permission_classes=[IsTechnician])
    def duplicate_candidates(self, request):
        """Sugere pares de chamados ativos com textos parecidos (possíveis duplicados).

        Compara título e descrição dos chamados ativos mais recentes pelo
        coeficiente de Jaccard. Pares que já estão no mesmo grupo de
        duplicados não aparecem. Nada é confirmado automaticamente: em cada
        par, "ticket" é o chamado mais antigo e "possible_duplicate" o mais
        recente, prontos para /tickets/<ticket>/confirm-duplicate/.
        """
        limit = query_number(request, "limit", default=10, minimum=1, maximum=50)
        min_score = query_number(request, "min_score", default=0.3, minimum=0.1, maximum=1.0, cast=float)
        recent_active = self.get_queryset().exclude(status__in=FINISHED_STATUSES).order_by("-created_at")[:DUPLICATE_POOL_SIZE]
        tickets = {ticket.pk: ticket for ticket in recent_active}
        documents = [(ticket_id, f"{ticket.title} {ticket.description}") for ticket_id, ticket in tickets.items()]
        pairs = find_duplicate_candidates(documents, min_score, skip_pair=load_duplicate_groups().connected)
        results = [
            {
                "score": round(score, 2),
                "common_terms": common_terms,
                "ticket": self.get_serializer(tickets[older_id]).data,
                "possible_duplicate": self.get_serializer(tickets[newer_id]).data,
            }
            for older_id, newer_id, score, common_terms in pairs[:limit]
        ]
        return Response({"count": len(pairs), "results": results})

    @extend_schema(request=ConfirmDuplicateSerializer, responses={201: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="confirm-duplicate", permission_classes=[IsTechnician])
    @transaction.atomic
    def confirm_duplicate(self, request, pk=None):
        """Confirma que outro chamado é duplicado deste, criando uma ligação do Union-Find.

        Corpo: {"duplicate_ticket_id": <id>}. As validações ficam em
        services.register_duplicate. Retorna a ligação criada e o grupo
        resultante (IDs em ordem crescente).
        """
        ticket = self.get_object()
        serializer = ConfirmDuplicateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        link = register_duplicate(ticket, serializer.validated_data["duplicate_ticket_id"], request.user)
        audit(request, "TICKET_DUPLICATE_CONFIRMED", f"ticket:{ticket.pk}", {"duplicado": link.duplicate_id})
        group = next(members for members in load_duplicate_groups().groups() if ticket.pk in members)
        return Response(
            {"id": link.pk, "ticket_id": ticket.pk, "duplicate_ticket_id": link.duplicate_id, "confirmed_by_name": request.user.name, "created_at": link.created_at, "group": group},
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(responses=OpenApiTypes.OBJECT, filters=False)
    @action(detail=False, methods=["get"], url_path="duplicate-groups", permission_classes=[IsTechnician])
    def duplicate_groups(self, request):
        """Grupos de chamados confirmados como duplicados, calculados com Union-Find.

        Cada grupo traz main_ticket_id (o chamado mais antigo), size e os
        chamados em ordem de abertura. Chamados excluídos logicamente não são
        exibidos, mas continuam ligando os demais membros do grupo.
        """
        groups = load_duplicate_groups().groups()
        tickets = self.get_queryset().in_bulk([ticket_id for group in groups for ticket_id in group])
        results = []
        for group in groups:
            visible = [tickets[ticket_id] for ticket_id in group if ticket_id in tickets]
            if len(visible) < 2:
                continue
            results.append({"main_ticket_id": visible[0].pk, "size": len(visible), "tickets": self.get_serializer(visible, many=True).data})
        # Grupos maiores primeiro; no empate, os mais recentes.
        results.sort(key=lambda group: (-group["size"], -group["main_ticket_id"]))
        return Response({"count": len(results), "results": results})


@extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
@api_view(["GET"])
def download_attachment(request, pk):
    """Faz o download de um anexo, verificando se o usuário pode ver o chamado.

    Os arquivos ficam fora de qualquer pasta pública; esta view é o único
    caminho de acesso. Colaboradores só baixam anexos dos próprios chamados,
    e anexos de chamados excluídos não ficam disponíveis. Se o anexo não for
    visível, a resposta é 404, sem revelar que ele existe.
    """
    visible = Ticket.objects.filter(deleted_at__isnull=True)
    if not is_technician(request.user):
        visible = visible.filter(requester=request.user)
    attachment = get_object_or_404(Attachment.objects.filter(ticket__in=visible), pk=pk)
    try:
        # as_attachment força o download, com o nome original do arquivo.
        return FileResponse(attachment.file.open("rb"), as_attachment=True, filename=attachment.original_name, content_type=attachment.mime_type)
    except FileNotFoundError as exc:
        # Registro existe no banco, mas o arquivo sumiu do disco.
        raise Http404 from exc
