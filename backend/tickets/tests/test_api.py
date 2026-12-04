"""Testes da API de chamados: visibilidade, abertura, edição, filtros,
anexos e rotas de triagem (fila de prioridade e duplicidade).
"""

import shutil
import tempfile
from datetime import timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APITestCase

from core.tests_utils import make_category, make_equipment_type, make_sector, make_ticket, make_user
from tickets.models import Attachment, DuplicateLink, Ticket, TicketHistory

LIST_URL = "/api/v1/tickets/"
# Pasta temporária para os anexos gravados durante os testes (removida no final).
TEMP_MEDIA = tempfile.mkdtemp(prefix="chamar-testes-")


def tearDownModule():
    """Remove a pasta temporária de anexos ao final do módulo."""
    shutil.rmtree(TEMP_MEDIA, ignore_errors=True)


def png_bytes(size=(2, 2)):
    """Gera em memória uma imagem PNG válida e minúscula usando o Pillow."""
    buffer = BytesIO()
    Image.new("RGB", size, color=(255, 0, 0)).save(buffer, format="PNG")
    return buffer.getvalue()


def ids(resp):
    """Extrai os IDs dos chamados de uma resposta paginada."""
    return [item["id"] for item in resp.data["results"]]


class VisibilityTests(APITestCase):
    """Quem pode ver quais chamados."""

    def setUp(self):
        self.ana = make_user()
        self.bruno = make_user()
        self.tech = make_user(role="TECNICO")
        self.ticket_ana = make_ticket(self.ana)
        self.ticket_bruno = make_ticket(self.bruno)

    def test_colaborador_ve_somente_os_proprios_chamados(self):
        """A listagem de um colaborador contém apenas os chamados abertos por ele."""
        self.client.force_authenticate(self.ana)
        self.assertEqual(ids(self.client.get(LIST_URL)), [self.ticket_ana.pk])

    def test_tecnico_ve_todos_os_chamados(self):
        """Técnicos enxergam os chamados de todos os solicitantes."""
        self.client.force_authenticate(self.tech)
        self.assertEqual(set(ids(self.client.get(LIST_URL))), {self.ticket_ana.pk, self.ticket_bruno.pk})

    def test_chamado_de_outra_pessoa_retorna_404(self):
        """O detalhe de um chamado alheio responde 404, sem revelar que ele existe."""
        self.client.force_authenticate(self.ana)
        self.assertEqual(self.client.get(f"{LIST_URL}{self.ticket_bruno.pk}/").status_code, 404)

    def test_usuario_anonimo_recebe_401(self):
        """Sem autenticação, a API de chamados responde 401."""
        self.assertEqual(self.client.get(LIST_URL).status_code, 401)

    def test_listagem_e_paginada(self):
        """A listagem retorna o formato paginado (count/results)."""
        self.client.force_authenticate(self.tech)
        resp = self.client.get(LIST_URL)
        self.assertEqual(resp.data["count"], 2)
        self.assertIn("results", resp.data)

    def test_delete_http_nao_e_permitido(self):
        """O método DELETE não existe na API: a exclusão é apenas lógica (405)."""
        self.client.force_authenticate(self.tech)
        self.assertEqual(self.client.delete(f"{LIST_URL}{self.ticket_ana.pk}/").status_code, 405)


class CreateTicketTests(APITestCase):
    """Abertura de chamados."""

    def setUp(self):
        self.user = make_user()
        self.category = make_category()
        self.client.force_authenticate(self.user)

    def payload(self, **kw):
        data = {"title": "Impressora sem tinta", "description": "A impressora do 2º andar não imprime.", "urgency_perceived": "ALTA", "category": self.category.pk}
        data.update(kw)
        return data

    def test_cria_chamado_com_solicitante_e_setor_do_usuario(self):
        """O solicitante e o setor vêm do usuário logado; o status inicial é ABERTO."""
        resp = self.client.post(LIST_URL, self.payload(), format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        ticket = Ticket.objects.get(pk=resp.data["id"])
        self.assertEqual(ticket.requester, self.user)
        self.assertEqual(ticket.sector, self.user.sector)
        self.assertEqual(ticket.status, Ticket.Status.OPEN)
        self.assertRegex(resp.data["number"] or ticket.number, r"^CH-\d{4}-\d{6}$")

    def test_campos_de_controle_enviados_no_corpo_sao_ignorados(self):
        """Setor, status, prioridade e técnico informados pelo cliente são ignorados."""
        outro_setor = make_sector()
        tech = make_user(role="TECNICO")
        resp = self.client.post(LIST_URL, self.payload(sector=outro_setor.pk, status="RESOLVIDO", priority="CRITICA", technician=str(tech.pk), rating=5), format="json")
        self.assertEqual(resp.status_code, 201)
        ticket = Ticket.objects.get(pk=resp.data["id"])
        self.assertEqual(ticket.sector, self.user.sector)
        self.assertEqual(ticket.status, Ticket.Status.OPEN)
        self.assertEqual(ticket.priority, Ticket.Priority.MEDIUM)
        self.assertIsNone(ticket.technician)
        self.assertIsNone(ticket.rating)

    def test_abertura_gera_primeiro_registro_do_historico(self):
        """A criação registra no histórico a passagem para ABERTO com a urgência informada."""
        resp = self.client.post(LIST_URL, self.payload(), format="json")
        registro = TicketHistory.objects.get(ticket_id=resp.data["id"])
        self.assertEqual((registro.previous_status, registro.new_status), ("", "ABERTO"))
        self.assertEqual(registro.details["urgencia_percebida"], "ALTA")

    def test_usuario_sem_setor_nao_abre_chamado(self):
        """Um usuário sem setor vinculado recebe 400 ao tentar abrir chamado."""
        sem_setor = make_user(role="TECNICO")
        self.client.force_authenticate(sem_setor)
        resp = self.client.post(LIST_URL, self.payload(), format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("sector", resp.data["erro"]["detalhes"])

    def test_descricao_curta_e_recusada(self):
        """A descrição precisa ter pelo menos 10 caracteres (desconsiderando espaços)."""
        resp = self.client.post(LIST_URL, self.payload(description="   curta   "), format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("description", resp.data["erro"]["detalhes"])

    def test_categoria_inativa_e_recusada(self):
        """Não é possível abrir chamado em uma categoria desativada."""
        inativa = make_category(active=False)
        resp = self.client.post(LIST_URL, self.payload(category=inativa.pk), format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("category", resp.data["erro"]["detalhes"])

    def test_tipo_de_equipamento_inativo_e_recusado(self):
        """Um tipo de equipamento desativado não pode ser usado."""
        inativo = make_equipment_type(active=False)
        resp = self.client.post(LIST_URL, self.payload(equipment_type=inativo.pk), format="json")
        self.assertEqual(resp.status_code, 400)

    def test_urgencia_percebida_e_obrigatoria(self):
        """A urgência percebida deve ser informada e ser um valor válido."""
        data = self.payload()
        del data["urgency_perceived"]
        self.assertEqual(self.client.post(LIST_URL, data, format="json").status_code, 400)
        self.assertEqual(self.client.post(LIST_URL, self.payload(urgency_perceived="URGENTE"), format="json").status_code, 400)


class UpdateTicketTests(APITestCase):
    """Edição de chamados (PATCH)."""

    def setUp(self):
        self.user = make_user()
        self.tech = make_user(role="TECNICO")
        self.ticket = make_ticket(self.user)
        self.url = f"{LIST_URL}{self.ticket.pk}/"

    def test_colaborador_edita_titulo_de_chamado_aberto(self):
        """O colaborador pode corrigir o título enquanto o chamado está ABERTO."""
        self.client.force_authenticate(self.user)
        resp = self.client.patch(self.url, {"title": "Novo título"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["title"], "Novo título")

    def test_colaborador_nao_altera_prioridade(self):
        """A prioridade final é somente leitura para o colaborador e permanece inalterada."""
        self.client.force_authenticate(self.user)
        self.client.patch(self.url, {"priority": "CRITICA"}, format="json")
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.priority, Ticket.Priority.MEDIUM)

    def test_colaborador_nao_edita_chamado_em_atendimento(self):
        """Depois que o atendimento começou, o colaborador não pode editar (409)."""
        Ticket.objects.filter(pk=self.ticket.pk).update(status=Ticket.Status.IN_PROGRESS)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.patch(self.url, {"title": "Outro"}, format="json").status_code, 409)

    def test_tecnico_altera_prioridade_e_gera_historico(self):
        """O técnico pode alterar a prioridade, e a mudança vai para o histórico (anterior/novo)."""
        self.client.force_authenticate(self.tech)
        resp = self.client.patch(self.url, {"priority": "CRITICA"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["priority"], "CRITICA")
        registro = TicketHistory.objects.filter(ticket=self.ticket).last()
        self.assertEqual(registro.details["campos_alterados"]["prioridade"], {"anterior": "MEDIA", "novo": "CRITICA"})


class FilterAndSearchTests(APITestCase):
    """Filtros e busca na listagem."""

    def setUp(self):
        self.tech = make_user(role="TECNICO")
        user = make_user()
        self.aberto = make_ticket(user, title="Impressora travada")
        self.resolvido = make_ticket(user, title="Senha expirada", status=Ticket.Status.RESOLVED)
        self.antigo = make_ticket(user, title="Mouse quebrado")
        Ticket.objects.filter(pk=self.antigo.pk).update(created_at=timezone.now() - timedelta(days=30))
        self.client.force_authenticate(self.tech)

    def test_filtro_por_status(self):
        """?status=RESOLVIDO retorna apenas os chamados resolvidos."""
        self.assertEqual(ids(self.client.get(LIST_URL, {"status": "RESOLVIDO"})), [self.resolvido.pk])

    def test_filtro_por_intervalo_de_datas(self):
        """data_inicio/data_fim limitam pela data de abertura (inclusive)."""
        hoje = timezone.localdate()
        recentes = ids(self.client.get(LIST_URL, {"data_inicio": (hoje - timedelta(days=5)).isoformat()}))
        self.assertNotIn(self.antigo.pk, recentes)
        self.assertIn(self.aberto.pk, recentes)
        antigos = ids(self.client.get(LIST_URL, {"data_fim": (hoje - timedelta(days=20)).isoformat()}))
        self.assertEqual(antigos, [self.antigo.pk])

    def test_busca_por_titulo(self):
        """?search= procura no número, título e descrição."""
        self.assertEqual(ids(self.client.get(LIST_URL, {"search": "impressora"})), [self.aberto.pk])

    def test_busca_por_numero(self):
        """É possível encontrar o chamado pelo número CH-AAAA-NNNNNN."""
        self.aberto.refresh_from_db()
        self.assertEqual(ids(self.client.get(LIST_URL, {"search": self.aberto.number})), [self.aberto.pk])

    def test_ordenacao_padrao_mais_recentes_primeiro(self):
        """Sem parâmetros, os chamados mais recentes aparecem primeiro."""
        self.assertEqual(ids(self.client.get(LIST_URL))[-1], self.antigo.pk)


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class AttachmentTests(APITestCase):
    """Envio e download de anexos com validação do conteúdo real."""

    def setUp(self):
        self.user = make_user()
        self.tech = make_user(role="TECNICO")
        self.ticket = make_ticket(self.user)
        self.url = f"{LIST_URL}{self.ticket.pk}/attachments/"
        self.client.force_authenticate(self.user)

    def upload(self, name, content, content_type):
        return self.client.post(self.url, {"file": SimpleUploadedFile(name, content, content_type=content_type)}, format="multipart")

    def test_png_valido_e_aceito(self):
        """Uma imagem PNG real é aceita, com MIME detectado e nome original preservados."""
        resp = self.upload("print.png", png_bytes(), "image/png")
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data["mime_type"], "image/png")
        self.assertEqual(resp.data["original_name"], "print.png")
        self.assertIn(f"/api/v1/attachments/{resp.data['id']}/download/", resp.data["download_url"])
        self.assertNotIn("file", resp.data)

    def test_pdf_valido_e_aceito(self):
        """Um PDF com cabeçalho %PDF- e marcador %%EOF é aceito."""
        resp = self.upload("doc.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n", "application/pdf")
        self.assertEqual(resp.status_code, 201)

    def test_arquivo_falso_com_extensao_png_e_recusado(self):
        """Um texto renomeado para .png é recusado, pois o conteúdo não é imagem."""
        resp = self.upload("falso.png", b"isto nao e uma imagem", "image/png")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(Attachment.objects.count(), 0)

    def test_pdf_truncado_e_recusado(self):
        """Um PDF sem o marcador final %%EOF é considerado inválido."""
        self.assertEqual(self.upload("doc.pdf", b"%PDF-1.4 conteudo incompleto", "application/pdf").status_code, 400)

    def test_extensao_nao_permitida_e_recusada(self):
        """Somente PNG, JPG, JPEG e PDF são aceitos (ex.: .exe é recusado)."""
        self.assertEqual(self.upload("virus.exe", b"MZ....", "application/octet-stream").status_code, 400)

    def test_tipo_declarado_diferente_da_extensao_e_recusado(self):
        """O Content-Type precisa corresponder à extensão do arquivo."""
        self.assertEqual(self.upload("foto.png", png_bytes(), "image/jpeg").status_code, 400)

    def test_png_com_extensao_jpg_e_recusado(self):
        """Uma imagem PNG renomeada para .jpg é recusada (conteúdo não corresponde à extensão)."""
        self.assertEqual(self.upload("foto.jpg", png_bytes(), "image/jpeg").status_code, 400)

    def test_arquivo_acima_de_5_mib_e_recusado(self):
        """Arquivos maiores que 5 MiB são recusados."""
        grande = b"%PDF-" + b"0" * (5 * 1024 * 1024) + b"%%EOF"
        resp = self.upload("grande.pdf", grande, "application/pdf")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("5 MiB", str(resp.data))

    def test_anexo_em_chamado_fechado_e_recusado(self):
        """Chamados FECHADOS não aceitam novos anexos (409)."""
        Ticket.objects.filter(pk=self.ticket.pk).update(status=Ticket.Status.CLOSED, resolved_at=timezone.now())
        self.assertEqual(self.upload("print.png", png_bytes(), "image/png").status_code, 409)

    def download(self, user, attachment_id):
        self.client.force_authenticate(user)
        resp = self.client.get(f"/api/v1/attachments/{attachment_id}/download/")
        if resp.status_code == 200:
            # Consumir todo o conteúdo faz o cliente de testes fechar o arquivo.
            content = b"".join(resp.streaming_content)
            return resp, content
        return resp, None

    def test_download_pelo_solicitante_e_pelo_tecnico(self):
        """O solicitante e os técnicos conseguem baixar o anexo com o conteúdo original."""
        conteudo = png_bytes()
        attachment_id = self.upload("print.png", conteudo, "image/png").data["id"]
        for user in (self.user, self.tech):
            with self.subTest(user=user.role):
                resp, baixado = self.download(user, attachment_id)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(baixado, conteudo)
                self.assertIn("attachment", resp["Content-Disposition"])

    def test_outro_colaborador_recebe_404_no_download(self):
        """Um colaborador não consegue baixar anexo de chamado alheio (404)."""
        attachment_id = self.upload("print.png", png_bytes(), "image/png").data["id"]
        resp, _ = self.download(make_user(), attachment_id)
        self.assertEqual(resp.status_code, 404)

    def test_anexo_de_chamado_excluido_nao_e_baixado(self):
        """Anexos de chamados excluídos logicamente ficam indisponíveis (404)."""
        attachment_id = self.upload("print.png", png_bytes(), "image/png").data["id"]
        Ticket.objects.filter(pk=self.ticket.pk).update(deleted_at=timezone.now())
        resp, _ = self.download(self.tech, attachment_id)
        self.assertEqual(resp.status_code, 404)


class PriorityQueueApiTests(APITestCase):
    """Rota /tickets/priority-queue/."""

    URL = f"{LIST_URL}priority-queue/"

    def setUp(self):
        self.tech = make_user(role="TECNICO")
        user = make_user()
        self.user = user
        self.baixa = make_ticket(user, priority="BAIXA")
        self.critica = make_ticket(user, priority="CRITICA")
        self.alta_antiga = make_ticket(user, priority="ALTA")
        self.alta_nova = make_ticket(user, priority="ALTA")
        Ticket.objects.filter(pk=self.alta_antiga.pk).update(created_at=timezone.now() - timedelta(days=2))
        self.resolvida = make_ticket(user, priority="CRITICA", status=Ticket.Status.RESOLVED)

    def test_ordem_da_fila(self):
        """Ativos por prioridade (mais recente no empate) e finalizados no fim, com posição na fila."""
        self.client.force_authenticate(self.tech)
        resp = self.client.get(self.URL, {"limit": 50})
        self.assertEqual(resp.status_code, 200)
        esperado = [self.critica.pk, self.alta_nova.pk, self.alta_antiga.pk, self.baixa.pk, self.resolvida.pk]
        self.assertEqual([item["id"] for item in resp.data["results"]], esperado)
        self.assertEqual([item["queue_position"] for item in resp.data["results"]], [1, 2, 3, 4, 5])
        self.assertEqual(resp.data["count"], 5)

    def test_limite_de_itens(self):
        """?limit= limita os itens retornados, mas count informa o total da fila."""
        self.client.force_authenticate(self.tech)
        resp = self.client.get(self.URL, {"limit": 2})
        self.assertEqual(len(resp.data["results"]), 2)
        self.assertEqual(resp.data["count"], 5)

    def test_limite_invalido_retorna_400(self):
        """Valores de limit fora de 1..50 ou não numéricos retornam 400."""
        self.client.force_authenticate(self.tech)
        for valor in ("0", "51", "abc"):
            with self.subTest(limit=valor):
                self.assertEqual(self.client.get(self.URL, {"limit": valor}).status_code, 400)

    def test_colaborador_nao_acessa_a_fila(self):
        """A fila de atendimento é restrita a técnicos e administradores (403)."""
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(self.URL).status_code, 403)


class DuplicateApiTests(APITestCase):
    """Rotas de sugestão, confirmação e grupos de duplicados."""

    def setUp(self):
        self.tech = make_user(role="TECNICO")
        self.user = make_user()
        self.a = make_ticket(self.user, title="Impressora do financeiro", description="Impressora do financeiro não imprime nada")
        self.b = make_ticket(self.user, title="Impressora financeiro parada", description="A impressora do financeiro não imprime")
        self.c = make_ticket(self.user, title="Senha do e-mail", description="Minha senha do e-mail expirou hoje")
        self.client.force_authenticate(self.tech)

    def confirm(self, main, duplicate_id):
        return self.client.post(f"{LIST_URL}{main.pk}/confirm-duplicate/", {"duplicate_ticket_id": duplicate_id}, format="json")

    def test_sugere_par_parecido(self):
        """duplicate-candidates sugere o par com textos parecidos, com o mais antigo como 'ticket'."""
        resp = self.client.get(f"{LIST_URL}duplicate-candidates/")
        self.assertEqual(resp.status_code, 200)
        primeiro = resp.data["results"][0]
        self.assertEqual((primeiro["ticket"]["id"], primeiro["possible_duplicate"]["id"]), (self.a.pk, self.b.pk))
        self.assertIn("impressora", primeiro["common_terms"])
        self.assertGreaterEqual(primeiro["score"], 0.3)

    def test_sugestoes_ignoram_chamados_finalizados_e_ja_agrupados(self):
        """Pares com chamado finalizado ou já confirmados como duplicados não são sugeridos."""
        DuplicateLink.objects.create(ticket=self.a, duplicate=self.b, confirmed_by=self.tech)
        self.assertEqual(self.client.get(f"{LIST_URL}duplicate-candidates/").data["count"], 0)
        DuplicateLink.objects.all().delete()
        Ticket.objects.filter(pk=self.b.pk).update(status=Ticket.Status.CANCELED)
        self.assertEqual(self.client.get(f"{LIST_URL}duplicate-candidates/").data["count"], 0)

    def test_min_score_invalido_retorna_400(self):
        """min_score precisa estar entre 0.1 e 1."""
        self.assertEqual(self.client.get(f"{LIST_URL}duplicate-candidates/", {"min_score": "2"}).status_code, 400)

    def test_confirmar_duplicidade(self):
        """A confirmação cria a ligação (201), devolve o grupo e registra no histórico dos dois chamados."""
        resp = self.confirm(self.a, self.b.pk)
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data["group"], sorted([self.a.pk, self.b.pk]))
        self.assertTrue(DuplicateLink.objects.filter(ticket=self.a, duplicate=self.b).exists())
        for ticket in (self.a, self.b):
            self.assertTrue(TicketHistory.objects.filter(ticket=ticket, details__has_key="duplicidade").exists())

    def test_chamado_nao_duplica_ele_mesmo(self):
        """Confirmar um chamado como duplicado dele próprio retorna 400."""
        self.assertEqual(self.confirm(self.a, self.a.pk).status_code, 400)

    def test_duplicado_inexistente_retorna_400(self):
        """Um ID de chamado inexistente retorna 400."""
        self.assertEqual(self.confirm(self.a, 999999).status_code, 400)

    def test_duplicado_finalizado_retorna_409(self):
        """O chamado indicado como duplicado precisa estar ativo (409 se finalizado)."""
        Ticket.objects.filter(pk=self.b.pk).update(status=Ticket.Status.RESOLVED, resolved_at=timezone.now())
        self.assertEqual(self.confirm(self.a, self.b.pk).status_code, 409)

    def test_chamados_ja_no_mesmo_grupo_retornam_409(self):
        """Se a-b e b-c já foram confirmados, confirmar c-a é redundante (409)."""
        self.assertEqual(self.confirm(self.a, self.b.pk).status_code, 201)
        self.assertEqual(self.confirm(self.b, self.c.pk).status_code, 201)
        self.assertEqual(self.confirm(self.c, self.a.pk).status_code, 409)
        self.assertEqual(self.confirm(self.a, self.b.pk).status_code, 409)

    def test_colaborador_nao_confirma_duplicidade(self):
        """Somente técnicos e administradores confirmam duplicidades (403)."""
        self.client.force_authenticate(self.user)
        self.assertEqual(self.confirm(self.a, self.b.pk).status_code, 403)

    def test_grupos_de_duplicados(self):
        """duplicate-groups mostra o grupo formado, com o chamado mais antigo como principal."""
        self.confirm(self.a, self.b.pk)
        self.confirm(self.c, self.b.pk)
        resp = self.client.get(f"{LIST_URL}duplicate-groups/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["count"], 1)
        grupo = resp.data["results"][0]
        self.assertEqual(grupo["main_ticket_id"], self.a.pk)
        self.assertEqual(grupo["size"], 3)
        self.assertEqual([t["id"] for t in grupo["tickets"]], [self.a.pk, self.b.pk, self.c.pk])
