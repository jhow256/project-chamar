"""Testes das notificações por e-mail, da lixeira de chamados e do link de redefinição de senha.

Os e-mails são capturados pelo backend de memória do Django (mail.outbox),
que o executor de testes ativa automaticamente. Como as notificações só
saem depois do commit, os testes usam captureOnCommitCallbacks(execute=True).
"""

from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from organization.models import Sector
from tickets.models import Category, Ticket


class BaseCenario(APITestCase):
    """Cria setor, categoria, um colaborador e um técnico para os testes."""

    def setUp(self):
        # Zera o contador do limite de pedidos (guardado em cache) entre os testes.
        cache.clear()
        self.setor = Sector.objects.create(name="GINF")
        self.categoria = Category.objects.create(name="Hardware")
        self.colaborador = User.objects.create_user("colab@teste.local", "SenhaForte@2026", name="Ana Colaboradora", sector=self.setor)
        self.tecnico = User.objects.create_user("tec@teste.local", "SenhaForte@2026", name="Bruno Técnico", role=User.Role.TECHNICIAN, sector=self.setor)

    def abrir_chamado(self):
        """Abre um chamado pela API, como o colaborador, e devolve o objeto salvo."""
        self.client.force_authenticate(self.colaborador)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/api/v1/tickets/", {"title": "Impressora parada", "description": "A impressora do setor não liga desde cedo.", "category": self.categoria.pk, "urgency_perceived": "ALTA"})
        self.assertEqual(response.status_code, 201, response.data)
        return Ticket.objects.get(pk=response.data["id"])


class NotificacaoTests(BaseCenario):
    """Regras de quem recebe e-mail em cada evento do chamado."""

    def test_abertura_envia_confirmacao_ao_solicitante(self):
        """Ao abrir um chamado, o solicitante recebe um e-mail com o número e o link."""
        ticket = self.abrir_chamado()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["colab@teste.local"])
        self.assertIn(ticket.number, mail.outbox[0].subject)
        self.assertIn(f"/chamados/{ticket.pk}", mail.outbox[0].body)

    def test_atribuicao_avisa_solicitante_e_nao_avisa_o_tecnico_que_agiu(self):
        """Quando o técnico assume, só o solicitante é avisado (quem agiu não recebe e-mail)."""
        ticket = self.abrir_chamado()
        mail.outbox.clear()
        self.client.force_authenticate(self.tecnico)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/api/v1/tickets/{ticket.pk}/assign/")
        destinatarios = {email for message in mail.outbox for email in message.to}
        self.assertEqual(destinatarios, {"colab@teste.local"})
        self.assertTrue(any("Bruno Técnico" in message.body for message in mail.outbox))

    def test_resolucao_envia_solucao_ao_solicitante(self):
        """Ao resolver, o e-mail do solicitante traz o texto da solução."""
        ticket = self.abrir_chamado()
        self.client.force_authenticate(self.tecnico)
        self.client.post(f"/api/v1/tickets/{ticket.pk}/assign/")
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/api/v1/tickets/{ticket.pk}/resolve/", {"solution": "Cabo de energia substituído."})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Resolvido", mail.outbox[0].subject)
        self.assertIn("Cabo de energia substituído.", mail.outbox[0].body)

    def test_comentario_do_tecnico_vai_para_o_solicitante(self):
        """O comentário é enviado à outra parte da conversa."""
        ticket = self.abrir_chamado()
        self.client.force_authenticate(self.tecnico)
        self.client.post(f"/api/v1/tickets/{ticket.pk}/assign/")
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/api/v1/tickets/{ticket.pk}/comments/", {"text": "Pode verificar se a tomada está ligada?"})
        self.assertEqual([message.to for message in mail.outbox], [["colab@teste.local"]])

    def test_comentario_do_solicitante_vai_para_o_tecnico(self):
        """O comentário do solicitante chega ao técnico responsável."""
        ticket = self.abrir_chamado()
        self.client.force_authenticate(self.tecnico)
        self.client.post(f"/api/v1/tickets/{ticket.pk}/assign/")
        self.client.force_authenticate(self.colaborador)
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/api/v1/tickets/{ticket.pk}/comments/", {"text": "A tomada está ligada, sim."})
        self.assertEqual([message.to for message in mail.outbox], [["tec@teste.local"]])

    def test_usuario_anonimizado_ou_inativo_nao_recebe_email(self):
        """Usuários inativos ou anonimizados (LGPD) nunca recebem notificações."""
        ticket = self.abrir_chamado()
        self.colaborador.is_active = False
        self.colaborador.anonymized_at = timezone.now()
        self.colaborador.save()
        mail.outbox.clear()
        self.client.force_authenticate(self.tecnico)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/api/v1/tickets/{ticket.pk}/assign/")
        self.assertEqual(mail.outbox, [])

    @override_settings(NOTIFICATIONS_ENABLED=False)
    def test_notificacoes_podem_ser_desligadas(self):
        """Com NOTIFICATIONS_ENABLED desligado, nenhum e-mail é enviado."""
        self.abrir_chamado()
        self.assertEqual(mail.outbox, [])

    def test_fechamento_automatico_avisa_os_envolvidos(self):
        """O comando close_resolved avisa solicitante e técnico do fechamento automático."""
        ticket = self.abrir_chamado()
        self.client.force_authenticate(self.tecnico)
        self.client.post(f"/api/v1/tickets/{ticket.pk}/assign/")
        self.client.post(f"/api/v1/tickets/{ticket.pk}/resolve/", {"solution": "Equipamento trocado."})
        Ticket.objects.filter(pk=ticket.pk).update(resolved_at=timezone.now() - timedelta(days=10))
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            call_command("close_resolved", "--days", "5", stdout=open("NUL" if __import__("os").name == "nt" else "/dev/null", "w"))
        destinatarios = {email for message in mail.outbox for email in message.to}
        self.assertEqual(destinatarios, {"colab@teste.local", "tec@teste.local"})
        self.assertEqual(Ticket.objects.get(pk=ticket.pk).status, Ticket.Status.CLOSED)


class LixeiraTests(BaseCenario):
    """Listagem dos chamados excluídos logicamente (?excluidos=1)."""

    def test_tecnico_lista_somente_excluidos_e_restaura(self):
        """O técnico vê na lixeira só os excluídos e, ao restaurar, o chamado volta à fila."""
        ativo = self.abrir_chamado()
        excluido = self.abrir_chamado()
        self.client.force_authenticate(self.tecnico)
        self.client.post(f"/api/v1/tickets/{excluido.pk}/delete/")

        lixeira = self.client.get("/api/v1/tickets/", {"excluidos": "1"}).data["results"]
        self.assertEqual([item["id"] for item in lixeira], [excluido.pk])
        fila = self.client.get("/api/v1/tickets/").data["results"]
        self.assertEqual([item["id"] for item in fila], [ativo.pk])

        self.client.post(f"/api/v1/tickets/{excluido.pk}/restore/")
        self.assertEqual(self.client.get("/api/v1/tickets/", {"excluidos": "1"}).data["count"], 0)

    def test_colaborador_nao_acessa_a_lixeira(self):
        """Para o colaborador o parâmetro é ignorado: ele continua vendo só os próprios chamados ativos."""
        ticket = self.abrir_chamado()
        self.client.force_authenticate(self.tecnico)
        self.client.post(f"/api/v1/tickets/{ticket.pk}/delete/")
        self.client.force_authenticate(self.colaborador)
        self.assertEqual(self.client.get("/api/v1/tickets/", {"excluidos": "1"}).data["count"], 0)


class AuditoriaLoginTests(BaseCenario):
    """O registro de auditoria do login identifica quem entrou."""

    def test_login_registra_o_usuario_na_auditoria(self):
        """Antes da correção o login era gravado como anônimo; agora traz o usuário autenticado."""
        from audit.models import AuditLog

        response = self.client.post("/api/v1/auth/login/", {"email": "colab@teste.local", "password": "SenhaForte@2026"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(AuditLog.objects.get(action="LOGIN").user, self.colaborador)


@override_settings(FRONTEND_URL="https://chamar.exemplo")
class LinkRedefinicaoSenhaTests(BaseCenario):
    """O e-mail de recuperação leva à página /redefinir-senha do frontend."""

    def test_email_contem_link_que_funciona_na_confirmacao(self):
        """O link do e-mail traz uid e token válidos, aceitos por password-reset/confirm/."""
        self.client.post("/api/v1/auth/password-reset/", {"email": "colab@teste.local"})
        self.assertEqual(len(mail.outbox), 1)
        corpo = mail.outbox[0].body
        self.assertIn("https://chamar.exemplo/redefinir-senha?uid=", corpo)
        query = corpo.split("redefinir-senha?", 1)[1].split()[0]
        params = dict(item.split("=", 1) for item in query.split("&"))
        response = self.client.post("/api/v1/auth/password-reset/confirm/", {"user_id": params["uid"], "token": params["token"], "new_password": "NovaSenha@Forte2026"})
        self.assertEqual(response.status_code, 200, response.data)
        self.colaborador.refresh_from_db()
        self.assertTrue(self.colaborador.check_password("NovaSenha@Forte2026"))
