"""Testes do dashboard gerencial: indicadores, agrupamentos, série diária,
exportação CSV e filtros de período.
"""

import csv
import io
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from core.tests_utils import make_category, make_sector, make_ticket, make_user
from tickets.models import Ticket

BASE = "/api/v1/dashboard/"
S = Ticket.Status


class DashboardTestCase(APITestCase):
    """Cenário com chamados em vários status, criados há 1 dia.

    - 1 ABERTO, 1 EM_ATENDIMENTO, 1 AGUARDANDO_USUARIO, 1 CANCELADO;
    - 1 RESOLVIDO em 2 h (nota 4) e 1 FECHADO em 4 h (nota 2), ambos do técnico;
    - 1 chamado excluído logicamente, que nunca deve ser contado.
    """

    def setUp(self):
        self.tech = make_user(role="TECNICO", name="Técnico Teste")
        self.ti = make_sector(name="TI")
        self.rh = make_sector(name="RH")
        self.rede = make_category(name="Rede")
        self.hardware = make_category(name="Hardware")
        ana = make_user(sector=self.ti)
        bia = make_user(sector=self.rh)
        self.created = timezone.now() - timedelta(days=1)
        self.tickets = {
            "aberto": make_ticket(ana, category=self.rede),
            "atendimento": make_ticket(ana, category=self.rede, status=S.IN_PROGRESS),
            "aguardando": make_ticket(ana, category=self.hardware, status=S.WAITING),
            "cancelado": make_ticket(bia, category=self.hardware, status=S.CANCELED),
            "resolvido": make_ticket(bia, category=self.rede, status=S.RESOLVED, technician=self.tech, rating=4),
            "fechado": make_ticket(ana, category=self.rede, status=S.CLOSED, technician=self.tech, rating=2),
            "excluido": make_ticket(bia, category=self.hardware, deleted_at=timezone.now()),
        }
        Ticket.objects.update(created_at=self.created)
        Ticket.objects.filter(pk=self.tickets["resolvido"].pk).update(resolved_at=self.created + timedelta(hours=2))
        Ticket.objects.filter(pk=self.tickets["fechado"].pk).update(resolved_at=self.created + timedelta(hours=4))
        self.client.force_authenticate(self.tech)


class SummaryTests(DashboardTestCase):
    """Indicadores gerais (/dashboard/summary/)."""

    def test_contadores_por_situacao(self):
        """Total, abertos, em andamento (inclui aguardando) e concluídos (resolvidos + fechados)."""
        data = self.client.get(f"{BASE}summary/").data
        self.assertEqual(data["total"], 6)
        self.assertEqual(data["opened"], 1)
        self.assertEqual(data["in_progress"], 2)
        self.assertEqual(data["closed"], 2)

    def test_tempo_medio_de_resolucao_em_segundos(self):
        """O tempo médio de resolução é a média de (resolved_at - created_at): (2 h + 4 h) / 2 = 3 h."""
        data = self.client.get(f"{BASE}summary/").data
        self.assertAlmostEqual(data["average_resolution_seconds"], 3 * 3600, places=0)

    def test_avaliacao_media_e_taxa_de_resolucao(self):
        """Nota média (4 + 2) / 2 = 3 e taxa de resolução 2/6 = 33,33%."""
        data = self.client.get(f"{BASE}summary/").data
        self.assertAlmostEqual(float(data["average_rating"]), 3.0)
        self.assertEqual(data["resolution_rate"], 33.33)

    def test_periodo_sem_chamados(self):
        """Sem chamados no período, os indicadores são zero/nulos (sem divisão por zero)."""
        Ticket.objects.update(deleted_at=timezone.now())
        data = self.client.get(f"{BASE}summary/").data
        self.assertEqual(data["total"], 0)
        self.assertEqual(data["resolution_rate"], 0)
        self.assertIsNone(data["average_resolution_seconds"])

    def test_chamados_excluidos_nao_sao_contados(self):
        """Excluir logicamente um chamado o remove dos indicadores."""
        Ticket.objects.filter(pk=self.tickets["aberto"].pk).update(deleted_at=timezone.now())
        self.assertEqual(self.client.get(f"{BASE}summary/").data["total"], 5)


class GroupedTests(DashboardTestCase):
    """Agrupamentos por setor, categoria e técnico."""

    def test_por_setor(self):
        """Conta os chamados por setor, do maior para o menor (TI 4, RH 2)."""
        data = self.client.get(f"{BASE}by-sector/").data
        self.assertEqual(data, [{"sector__name": "TI", "total": 4}, {"sector__name": "RH", "total": 2}])

    def test_por_categoria(self):
        """Conta os chamados por categoria (Rede 4, Hardware 2), ignorando o excluído."""
        data = self.client.get(f"{BASE}by-category/").data
        self.assertEqual(data, [{"category__name": "Rede", "total": 4}, {"category__name": "Hardware", "total": 2}])

    def test_por_tecnico(self):
        """Conta os chamados concluídos por técnico, usando a data de resolução."""
        data = self.client.get(f"{BASE}by-technician/").data
        self.assertEqual(data, [{"technician__name": "Técnico Teste", "total": 2}])

    def test_reabertura_tira_o_chamado_da_produtividade(self):
        """Um chamado reaberto (sem resolved_at) não conta para o técnico."""
        Ticket.objects.filter(pk=self.tickets["resolvido"].pk).update(status=S.IN_PROGRESS, resolved_at=None)
        self.assertEqual(self.client.get(f"{BASE}by-technician/").data[0]["total"], 1)


class TimelineTests(DashboardTestCase):
    """Série diária (/dashboard/timeline/)."""

    def test_serie_diaria_soma_aberturas_e_resolucoes(self):
        """A série traz, por dia, os chamados abertos e resolvidos, em ordem de data."""
        data = self.client.get(f"{BASE}timeline/").data
        self.assertEqual(sum(d["opened"] for d in data), 6)
        self.assertEqual(sum(d["resolved"] for d in data), 2)
        datas = [d["date"] for d in data]
        self.assertEqual(datas, sorted(datas))
        self.assertIn(timezone.localdate(self.created).isoformat(), datas)


class ExportCsvTests(DashboardTestCase):
    """Exportação CSV (/dashboard/export.csv)."""

    def test_csv_com_bom_e_cabecalho(self):
        """O arquivo é CSV UTF-8 com BOM (para o Excel), para download, com uma linha por chamado."""
        resp = self.client.get(f"{BASE}export.csv")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp["Content-Type"].startswith("text/csv"))
        self.assertIn('attachment; filename="dashboard.csv"', resp["Content-Disposition"])
        self.assertTrue(resp.content.startswith(b"\xef\xbb\xbf"))
        linhas = list(csv.reader(io.StringIO(resp.content.decode("utf-8-sig"))))
        self.assertEqual(linhas[0][0], "Número")
        self.assertEqual(len(linhas) - 1, 6)

    def test_csv_nao_inclui_chamados_excluidos(self):
        """O chamado excluído logicamente não aparece na exportação."""
        excluido = Ticket.objects.get(pk=self.tickets["excluido"].pk)
        conteudo = self.client.get(f"{BASE}export.csv").content.decode("utf-8-sig")
        self.assertNotIn(excluido.number, conteudo)


class PeriodTests(DashboardTestCase):
    """Filtros de período pré-definidos e personalizados."""

    def setUp(self):
        super().setUp()
        antigo = make_ticket(make_user())
        Ticket.objects.filter(pk=antigo.pk).update(created_at=timezone.now() - timedelta(days=60))

    def total(self, **params):
        return self.client.get(f"{BASE}summary/", params).data["total"]

    def test_periodos_pre_definidos(self):
        """30d (padrão) ignora o chamado de 60 dias; 90d e tudo o incluem; hoje exclui os de ontem."""
        self.assertEqual(self.total(), 6)
        self.assertEqual(self.total(periodo="30d"), 6)
        self.assertEqual(self.total(periodo="7d"), 6)
        self.assertEqual(self.total(periodo="90d"), 7)
        self.assertEqual(self.total(periodo="tudo"), 7)
        self.assertEqual(self.total(periodo="hoje"), 0)

    def test_periodo_desconhecido_usa_30_dias(self):
        """Um valor de periodo desconhecido cai no padrão de 30 dias."""
        self.assertEqual(self.total(periodo="xyz"), 6)

    def test_datas_personalizadas(self):
        """data_inicio/data_fim definem o intervalo; data_fim inclui o dia inteiro."""
        hoje = timezone.localdate()
        inicio = (hoje - timedelta(days=70)).isoformat()
        fim = (hoje - timedelta(days=50)).isoformat()
        self.assertEqual(self.total(data_inicio=inicio, data_fim=fim), 1)
        self.assertEqual(self.total(data_inicio=inicio), 7)
        self.assertEqual(self.total(data_fim=timezone.localdate(self.created).isoformat()), 7)

    def test_data_invalida_retorna_400(self):
        """Uma data em formato inválido retorna 400."""
        resp = self.client.get(f"{BASE}summary/", {"data_inicio": "31/12/2026"})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("data_inicio", resp.data["erro"]["detalhes"])

    def test_inicio_depois_do_fim_retorna_400(self):
        """A data inicial não pode ser posterior à final."""
        resp = self.client.get(f"{BASE}summary/", {"data_inicio": "2026-05-10", "data_fim": "2026-05-01"})
        self.assertEqual(resp.status_code, 400)


class DashboardPermissionTests(APITestCase):
    """O dashboard é restrito a técnicos e administradores."""

    ROTAS = ["summary/", "by-sector/", "by-category/", "by-technician/", "timeline/", "export.csv"]

    def test_colaborador_recebe_403(self):
        """Colaboradores não acessam nenhuma rota do dashboard."""
        self.client.force_authenticate(make_user())
        for rota in self.ROTAS:
            with self.subTest(rota=rota):
                self.assertEqual(self.client.get(f"{BASE}{rota}").status_code, 403)

    def test_anonimo_recebe_401(self):
        """Sem login, o dashboard responde 401."""
        self.assertEqual(self.client.get(f"{BASE}summary/").status_code, 401)

    def test_admin_tem_acesso(self):
        """Administradores acessam o dashboard."""
        self.client.force_authenticate(make_user(role="ADMIN"))
        for rota in self.ROTAS:
            with self.subTest(rota=rota):
                self.assertEqual(self.client.get(f"{BASE}{rota}").status_code, 200)
