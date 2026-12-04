"""Testes do fluxo de atendimento (máquina de estados) dos chamados.

Exercitam a API como o frontend faria: mudanças de status, atribuição,
resolução, comentários, avaliação, exclusão lógica e o comando de
fechamento automático de chamados resolvidos.
"""

from datetime import timedelta
from io import StringIO

from django.core.management import CommandError, call_command
from django.utils import timezone
from rest_framework.test import APITestCase

from core.tests_utils import make_ticket, make_user
from tickets.models import Comment, Ticket, TicketHistory
from tickets.services import TRANSITIONS

S = Ticket.Status


class WorkflowBase(APITestCase):
    """Base com um colaborador (solicitante), um técnico e um chamado aberto."""

    def setUp(self):
        self.requester = make_user()
        self.tech = make_user(role="TECNICO")
        self.ticket = make_ticket(self.requester)

    def url(self, action, ticket=None):
        """Monta a URL de uma ação do chamado (ex.: /tickets/1/status/)."""
        return f"/api/v1/tickets/{(ticket or self.ticket).pk}/{action}/"

    def set_status(self, status, ticket=None, **extra):
        """Coloca o chamado em um status diretamente no banco (preparação do teste)."""
        ticket = ticket or self.ticket
        if status in (S.RESOLVED, S.CLOSED):
            extra.setdefault("resolved_at", timezone.now())
        Ticket.objects.filter(pk=ticket.pk).update(status=status, **extra)
        ticket.refresh_from_db()

    def change(self, user, status, solution="", ticket=None):
        """Chama POST /tickets/<id>/status/ autenticado como `user`."""
        self.client.force_authenticate(user)
        body = {"status": status}
        if solution:
            body["solution"] = solution
        return self.client.post(self.url("status", ticket), body, format="json")


class StateMachineTests(WorkflowBase):
    """Transições de status permitidas e proibidas."""

    def test_tecnico_executa_todas_as_transicoes_permitidas(self):
        """Toda transição prevista na máquina de estados é aceita para o técnico."""
        for origem, destinos in TRANSITIONS.items():
            for destino in destinos:
                with self.subTest(origem=origem, destino=destino):
                    self.set_status(origem)
                    resp = self.change(self.tech, destino, solution="Cabo de rede trocado.")
                    self.assertEqual(resp.status_code, 200, resp.data)
                    self.assertEqual(resp.data["status"], destino)

    def test_transicoes_inexistentes_retornam_409(self):
        """Transições fora da máquina de estados são recusadas com HTTP 409."""
        todos = [choice for choice, _ in S.choices]
        for origem in todos:
            for destino in set(todos) - set(TRANSITIONS[origem]):
                with self.subTest(origem=origem, destino=destino):
                    self.set_status(origem)
                    resp = self.change(self.tech, destino, solution="x")
                    self.assertEqual(resp.status_code, 409)
                    self.assertEqual(Ticket.objects.get(pk=self.ticket.pk).status, origem)

    def test_status_desconhecido_retorna_409(self):
        """Um status que nem existe também é tratado como transição inválida."""
        self.assertEqual(self.change(self.tech, "INVENTADO").status_code, 409)

    def test_estados_finais_nao_tem_saida(self):
        """FECHADO e CANCELADO são estados finais (sem transições de saída)."""
        self.assertEqual(TRANSITIONS[S.CLOSED], set())
        self.assertEqual(TRANSITIONS[S.CANCELED], set())

    def test_solicitante_pode_cancelar_chamado_aberto(self):
        """O próprio solicitante pode cancelar o chamado enquanto ele está ABERTO."""
        resp = self.change(self.requester, S.CANCELED)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], S.CANCELED)

    def test_solicitante_pode_reabrir_chamado_resolvido(self):
        """O solicitante pode reabrir (RESOLVIDO -> EM_ATENDIMENTO) se a solução não funcionou."""
        self.set_status(S.RESOLVED)
        resp = self.change(self.requester, S.IN_PROGRESS)
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.data["resolved_at"])

    def test_solicitante_pode_responder_quando_aguardando(self):
        """O solicitante pode devolver o chamado (AGUARDANDO_USUARIO -> EM_ATENDIMENTO)."""
        self.set_status(S.WAITING)
        self.assertEqual(self.change(self.requester, S.IN_PROGRESS).status_code, 200)

    def test_solicitante_nao_executa_transicoes_tecnicas(self):
        """Transições exclusivas da equipe técnica são recusadas ao solicitante (409)."""
        casos = [(S.OPEN, S.IN_PROGRESS), (S.IN_PROGRESS, S.WAITING), (S.IN_PROGRESS, S.RESOLVED), (S.RESOLVED, S.CLOSED)]
        for origem, destino in casos:
            with self.subTest(origem=origem, destino=destino):
                self.set_status(origem)
                self.assertEqual(self.change(self.requester, destino, solution="Resolvi.").status_code, 409)
                self.assertEqual(Ticket.objects.get(pk=self.ticket.pk).status, origem)

    def test_colaborador_nao_altera_chamado_de_outra_pessoa(self):
        """Outro colaborador nem enxerga o chamado: a resposta é 404."""
        intruso = make_user()
        self.assertEqual(self.change(intruso, S.CANCELED).status_code, 404)

    def test_resolver_exige_solucao(self):
        """Resolver sem descrever a solução retorna HTTP 400."""
        self.set_status(S.IN_PROGRESS)
        resp = self.change(self.tech, S.RESOLVED, solution="   ")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("solution", resp.data["erro"]["detalhes"])
        self.assertEqual(Ticket.objects.get(pk=self.ticket.pk).status, S.IN_PROGRESS)

    def test_resolver_preenche_solucao_e_data(self):
        """Ao resolver, a solução é gravada (sem espaços extras) e resolved_at é preenchido."""
        self.set_status(S.IN_PROGRESS)
        resp = self.change(self.tech, S.RESOLVED, solution="  Driver reinstalado.  ")
        self.assertEqual(resp.status_code, 200)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.solution, "Driver reinstalado.")
        self.assertIsNotNone(self.ticket.resolved_at)

    def test_reabertura_limpa_data_de_resolucao(self):
        """Ao reabrir um chamado resolvido, resolved_at volta a ser nulo."""
        self.set_status(S.RESOLVED)
        self.change(self.tech, S.IN_PROGRESS)
        self.ticket.refresh_from_db()
        self.assertIsNone(self.ticket.resolved_at)

    def test_cada_transicao_gera_historico(self):
        """Cada mudança de status cria um registro com status anterior, novo e autor."""
        self.change(self.tech, S.IN_PROGRESS)
        self.change(self.tech, S.WAITING)
        registros = list(TicketHistory.objects.filter(ticket=self.ticket).order_by("pk"))
        self.assertEqual([(r.previous_status, r.new_status) for r in registros], [(S.OPEN, S.IN_PROGRESS), (S.IN_PROGRESS, S.WAITING)])
        self.assertTrue(all(r.changed_by == self.tech for r in registros))

    def test_endpoint_de_historico_lista_a_linha_do_tempo(self):
        """GET /tickets/<id>/history/ devolve os registros em ordem cronológica."""
        self.change(self.tech, S.IN_PROGRESS)
        self.client.force_authenticate(self.requester)
        resp = self.client.get(self.url("history"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data[-1]["new_status"], S.IN_PROGRESS)
        self.assertEqual(resp.data[-1]["changed_by_name"], self.tech.name)


class ResolveAndAssignTests(WorkflowBase):
    """Atalhos /resolve/ e /assign/."""

    def test_resolve_pelo_tecnico(self):
        """POST /resolve/ com solução marca o chamado como RESOLVIDO."""
        self.set_status(S.IN_PROGRESS)
        self.client.force_authenticate(self.tech)
        resp = self.client.post(self.url("resolve"), {"solution": "Toner substituído."}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], S.RESOLVED)
        self.assertEqual(resp.data["solution"], "Toner substituído.")

    def test_resolve_sem_solucao_retorna_400(self):
        """POST /resolve/ sem solução é recusado com 400."""
        self.set_status(S.IN_PROGRESS)
        self.client.force_authenticate(self.tech)
        self.assertEqual(self.client.post(self.url("resolve"), {}, format="json").status_code, 400)

    def test_resolve_e_restrito_a_tecnicos(self):
        """O colaborador não pode usar o atalho /resolve/ (403)."""
        self.set_status(S.IN_PROGRESS)
        self.client.force_authenticate(self.requester)
        self.assertEqual(self.client.post(self.url("resolve"), {"solution": "Resolvi sozinho."}, format="json").status_code, 403)

    def test_assign_em_chamado_aberto_inicia_atendimento(self):
        """Assumir um chamado ABERTO define o técnico e muda o status para EM_ATENDIMENTO."""
        self.client.force_authenticate(self.tech)
        resp = self.client.post(self.url("assign"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], S.IN_PROGRESS)
        self.assertEqual(str(resp.data["technician"]), str(self.tech.pk))
        detalhes = [h.details for h in TicketHistory.objects.filter(ticket=self.ticket)]
        self.assertTrue(any("atribuicao" in d for d in detalhes))

    def test_assign_em_atendimento_apenas_troca_o_tecnico(self):
        """Em um chamado já em atendimento, assign troca o técnico sem mudar o status."""
        outro = make_user(role="TECNICO")
        self.set_status(S.WAITING, technician=outro)
        self.client.force_authenticate(self.tech)
        resp = self.client.post(self.url("assign"))
        self.assertEqual(resp.data["status"], S.WAITING)
        historico = TicketHistory.objects.filter(ticket=self.ticket).last()
        self.assertEqual(historico.details["atribuicao"]["anterior"], str(outro.pk))

    def test_assign_em_chamado_finalizado_retorna_409(self):
        """Não é possível assumir chamados RESOLVIDOS, FECHADOS ou CANCELADOS."""
        self.client.force_authenticate(self.tech)
        for status in (S.RESOLVED, S.CLOSED, S.CANCELED):
            with self.subTest(status=status):
                self.set_status(status)
                self.assertEqual(self.client.post(self.url("assign")).status_code, 409)

    def test_assign_e_restrito_a_tecnicos(self):
        """Colaboradores não podem assumir chamados (403)."""
        self.client.force_authenticate(self.requester)
        self.assertEqual(self.client.post(self.url("assign")).status_code, 403)


class CommentTests(WorkflowBase):
    """Comentários e seus efeitos no status."""

    def comment(self, user, text="Pode verificar novamente?"):
        self.client.force_authenticate(user)
        return self.client.post(self.url("comments"), {"text": text}, format="json")

    def test_comentario_registra_autor(self):
        """O autor do comentário é o usuário logado e aparece na listagem."""
        self.assertEqual(self.comment(self.requester).status_code, 201)
        resp = self.client.get(self.url("comments"))
        self.assertEqual(resp.data[0]["author_name"], self.requester.name)

    def test_resposta_do_solicitante_retoma_atendimento(self):
        """Quando o chamado aguarda o usuário e o solicitante comenta, ele volta para EM_ATENDIMENTO."""
        self.set_status(S.WAITING)
        self.assertEqual(self.comment(self.requester, "Já reiniciei o computador.").status_code, 201)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, S.IN_PROGRESS)

    def test_comentario_do_tecnico_nao_muda_status(self):
        """Comentário do técnico em chamado aguardando o usuário mantém o status."""
        self.set_status(S.WAITING)
        self.comment(self.tech, "Aguardo seu retorno.")
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, S.WAITING)

    def test_nao_aceita_comentarios_em_chamado_finalizado(self):
        """Chamados FECHADOS ou CANCELADOS não recebem comentários (409)."""
        for status in (S.CLOSED, S.CANCELED):
            with self.subTest(status=status):
                self.set_status(status)
                self.assertEqual(self.comment(self.requester).status_code, 409)
        self.assertEqual(Comment.objects.count(), 0)

    def test_comentario_vazio_e_recusado(self):
        """Um comentário sem texto é recusado com 400."""
        self.assertEqual(self.comment(self.requester, "").status_code, 400)


class RatingTests(WorkflowBase):
    """Avaliação do atendimento (nota de 1 a 5)."""

    def rate(self, user, rating):
        self.client.force_authenticate(user)
        return self.client.post(self.url("rate"), {"rating": rating}, format="json")

    def test_solicitante_avalia_chamado_resolvido(self):
        """O solicitante pode avaliar um chamado RESOLVIDO com nota de 1 a 5."""
        self.set_status(S.RESOLVED)
        resp = self.rate(self.requester, 5)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["rating"], 5)

    def test_chamado_fechado_tambem_pode_ser_avaliado(self):
        """Chamados FECHADOS também aceitam avaliação."""
        self.set_status(S.CLOSED)
        self.assertEqual(self.rate(self.requester, 3).status_code, 200)

    def test_somente_o_solicitante_avalia(self):
        """O técnico não pode avaliar o próprio atendimento (403)."""
        self.set_status(S.RESOLVED)
        self.assertEqual(self.rate(self.tech, 5).status_code, 403)

    def test_chamado_nao_resolvido_nao_pode_ser_avaliado(self):
        """Chamados ainda em andamento não podem ser avaliados (403)."""
        for status in (S.OPEN, S.IN_PROGRESS, S.WAITING, S.CANCELED):
            with self.subTest(status=status):
                self.set_status(status)
                self.assertEqual(self.rate(self.requester, 4).status_code, 403)

    def test_avaliacao_e_unica(self):
        """Depois de avaliado, o chamado não aceita nova nota (409)."""
        self.set_status(S.RESOLVED)
        self.rate(self.requester, 4)
        self.assertEqual(self.rate(self.requester, 1).status_code, 409)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.rating, 4)

    def test_nota_fora_do_intervalo_e_recusada(self):
        """Notas fora de 1..5 ou não numéricas retornam 400."""
        self.set_status(S.RESOLVED)
        for nota in (0, 6, "abc", None):
            with self.subTest(nota=nota):
                self.assertEqual(self.rate(self.requester, nota).status_code, 400)

    def test_avaliacao_gera_historico(self):
        """A nota fica registrada no histórico do chamado."""
        self.set_status(S.RESOLVED)
        self.rate(self.requester, 2)
        self.assertTrue(TicketHistory.objects.filter(ticket=self.ticket, details__avaliacao=2).exists())


class SoftDeleteTests(WorkflowBase):
    """Exclusão lógica e restauração de chamados."""

    def test_tecnico_exclui_logicamente(self):
        """A exclusão preenche deleted_at e o chamado some da listagem e do detalhe."""
        self.client.force_authenticate(self.tech)
        resp = self.client.post(self.url("delete"))
        self.assertEqual(resp.status_code, 200)
        self.assertIsNotNone(resp.data["deleted_at"])
        self.assertTrue(Ticket.objects.filter(pk=self.ticket.pk).exists())
        lista = self.client.get("/api/v1/tickets/")
        self.assertNotIn(self.ticket.pk, [t["id"] for t in lista.data["results"]])
        self.assertEqual(self.client.get(f"/api/v1/tickets/{self.ticket.pk}/").status_code, 404)

    def test_excluir_duas_vezes_retorna_409(self):
        """Excluir um chamado já excluído retorna conflito."""
        self.client.force_authenticate(self.tech)
        self.client.post(self.url("delete"))
        self.assertEqual(self.client.post(self.url("delete")).status_code, 409)

    def test_restaurar_chamado_excluido(self):
        """A restauração limpa deleted_at e o chamado volta a aparecer."""
        self.client.force_authenticate(self.tech)
        self.client.post(self.url("delete"))
        resp = self.client.post(self.url("restore"))
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.data["deleted_at"])
        self.assertEqual(self.client.get(f"/api/v1/tickets/{self.ticket.pk}/").status_code, 200)

    def test_restaurar_chamado_nao_excluido_retorna_409(self):
        """Restaurar um chamado que não está excluído retorna conflito."""
        self.client.force_authenticate(self.tech)
        self.assertEqual(self.client.post(self.url("restore")).status_code, 409)

    def test_colaborador_nao_exclui_nem_restaura(self):
        """Mesmo sendo o solicitante, o colaborador não pode excluir nem restaurar (403)."""
        self.client.force_authenticate(self.requester)
        self.assertEqual(self.client.post(self.url("delete")).status_code, 403)
        Ticket.objects.filter(pk=self.ticket.pk).update(deleted_at=timezone.now())
        self.assertEqual(self.client.post(self.url("restore")).status_code, 403)

    def test_exclusao_e_restauracao_geram_historico(self):
        """Exclusão e restauração ficam registradas no histórico."""
        self.client.force_authenticate(self.tech)
        self.client.post(self.url("delete"))
        self.client.post(self.url("restore"))
        detalhes = [h.details for h in TicketHistory.objects.filter(ticket=self.ticket)]
        self.assertIn({"exclusao_logica": True}, detalhes)
        self.assertIn({"restauracao": True}, detalhes)


class CloseResolvedCommandTests(WorkflowBase):
    """Comando de gerenciamento close_resolved (fechamento automático)."""

    def resolved_days_ago(self, days, ticket=None):
        """Coloca o chamado como RESOLVIDO há `days` dias."""
        self.set_status(S.RESOLVED, ticket=ticket, technician=self.tech, resolved_at=timezone.now() - timedelta(days=days))

    def run_command(self, **options):
        out = StringIO()
        call_command("close_resolved", stdout=out, **options)
        return out.getvalue()

    # Observação: este comando falhava no PostgreSQL (select_for_update + distinct);
    # o defeito foi encontrado por estes testes e corrigido durante o trabalho.
    def test_fecha_resolvidos_ha_mais_de_n_dias(self):
        """Chamados resolvidos há mais de N dias e sem comentários passam para FECHADO."""
        self.resolved_days_ago(6)
        saida = self.run_command(days=5)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, S.CLOSED)
        self.assertIn("1 chamado(s)", saida)
        registro = TicketHistory.objects.filter(ticket=self.ticket).last()
        self.assertEqual(registro.details, {"automatico": True, "dias_sem_interacao": 5})
        self.assertEqual(registro.changed_by, self.tech)

    def test_mantem_resolvidos_com_comentario_recente(self):
        """Um comentário dentro do prazo indica interação e impede o fechamento."""
        self.resolved_days_ago(6)
        Comment.objects.create(ticket=self.ticket, author=self.requester, text="Ainda está com problema.")
        recente = make_ticket(self.requester)
        self.resolved_days_ago(1, ticket=recente)
        self.run_command(days=5)
        self.ticket.refresh_from_db()
        recente.refresh_from_db()
        self.assertEqual(self.ticket.status, S.RESOLVED)
        self.assertEqual(recente.status, S.RESOLVED)

    def test_prazo_menor_que_um_dia_e_recusado(self):
        """--days 0 é inválido e gera CommandError."""
        with self.assertRaises(CommandError):
            self.run_command(days=0)
