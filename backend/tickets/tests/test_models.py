"""Testes das regras de integridade dos modelos de chamados.

Verificam as restrições implementadas no próprio PostgreSQL (CheckConstraint
e UniqueConstraint) e as proteções implementadas nos métodos save/delete,
que garantem a consistência dos dados mesmo fora da API.
"""

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from core.tests_utils import make_user, make_ticket
from tickets.models import DuplicateLink, Ticket, TicketHistory


class TicketModelTests(TestCase):
    """Regras do modelo Ticket."""

    def setUp(self):
        self.user = make_user()
        self.ticket = make_ticket(self.user)

    def assertIntegrityError(self, **campos):
        """Tenta gravar os campos com UPDATE direto e espera a recusa do banco."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            Ticket.objects.filter(pk=self.ticket.pk).update(**campos)

    def test_numero_gerado_no_formato_ch_ano_id(self):
        """Na criação, o número segue o formato CH-<ano>-<ID com 6 dígitos>."""
        self.ticket.refresh_from_db()
        self.assertRegex(self.ticket.number, r"^CH-\d{4}-\d{6}$")
        self.assertEqual(self.ticket.number, f"CH-{self.ticket.created_at.year}-{self.ticket.pk:06d}")

    def test_numeros_sao_unicos(self):
        """Dois chamados nunca recebem o mesmo número."""
        outro = make_ticket(self.user)
        self.assertNotEqual(self.ticket.number, outro.number)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Ticket.objects.filter(pk=outro.pk).update(number=self.ticket.number)

    def test_status_padrao_e_aberto_com_prioridade_media(self):
        """Um chamado novo começa ABERTO e com prioridade final MEDIA."""
        self.assertEqual(self.ticket.status, Ticket.Status.OPEN)
        self.assertEqual(self.ticket.priority, Ticket.Priority.MEDIUM)

    def test_exclusao_fisica_e_bloqueada(self):
        """delete() lança erro: chamados só podem ser excluídos logicamente."""
        with self.assertRaises(ValueError):
            self.ticket.delete()
        self.assertTrue(Ticket.objects.filter(pk=self.ticket.pk).exists())

    def test_banco_rejeita_status_invalido(self):
        """O PostgreSQL recusa um status fora da lista permitida."""
        self.assertIntegrityError(status="PERDIDO")

    def test_banco_rejeita_prioridade_invalida(self):
        """O PostgreSQL recusa uma prioridade final inválida."""
        self.assertIntegrityError(priority="URGENTE")

    def test_banco_rejeita_urgencia_invalida(self):
        """O PostgreSQL recusa uma urgência percebida inválida."""
        self.assertIntegrityError(urgency_perceived="AGORA")

    def test_banco_rejeita_avaliacao_fora_de_1_a_5(self):
        """A avaliação precisa ser nula ou estar entre 1 e 5."""
        self.assertIntegrityError(rating=6)
        self.assertIntegrityError(rating=0)
        # Valores válidos são aceitos.
        Ticket.objects.filter(pk=self.ticket.pk).update(rating=5)

    def test_banco_rejeita_resolvido_sem_data_de_resolucao(self):
        """Chamados RESOLVIDO ou FECHADO precisam ter resolved_at preenchido."""
        self.assertIntegrityError(status=Ticket.Status.RESOLVED, resolved_at=None)
        self.assertIntegrityError(status=Ticket.Status.CLOSED, resolved_at=None)
        Ticket.objects.filter(pk=self.ticket.pk).update(status=Ticket.Status.RESOLVED, resolved_at=timezone.now())

    def test_usuario_com_chamados_nao_pode_ser_apagado(self):
        """PROTECT: apagar um solicitante com chamados é impedido pelo banco/ORM."""
        with self.assertRaises(ProtectedError):
            self.user.delete()


class TicketHistoryModelTests(TestCase):
    """O histórico de status é somente de inserção."""

    def setUp(self):
        user = make_user()
        self.entry = TicketHistory.objects.create(ticket=make_ticket(user), previous_status="", new_status="ABERTO", changed_by=user)

    def test_historico_nao_pode_ser_alterado(self):
        """Salvar novamente um registro existente lança erro (imutável)."""
        self.entry.new_status = "CANCELADO"
        with self.assertRaises(ValueError):
            self.entry.save()
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.new_status, "ABERTO")

    def test_historico_nao_pode_ser_excluido(self):
        """delete() em um registro do histórico lança erro."""
        with self.assertRaises(ValueError):
            self.entry.delete()
        self.assertTrue(TicketHistory.objects.filter(pk=self.entry.pk).exists())


class DuplicateLinkModelTests(TestCase):
    """Restrições das ligações de duplicidade."""

    def setUp(self):
        self.tech = make_user(role="TECNICO")
        requester = make_user()
        self.a = make_ticket(requester)
        self.b = make_ticket(requester)

    def test_ligacao_repetida_e_rejeitada(self):
        """O mesmo par (chamado, duplicado) não pode ser registrado duas vezes."""
        DuplicateLink.objects.create(ticket=self.a, duplicate=self.b, confirmed_by=self.tech)
        with self.assertRaises(IntegrityError), transaction.atomic():
            DuplicateLink.objects.create(ticket=self.a, duplicate=self.b, confirmed_by=self.tech)

    def test_chamado_nao_pode_duplicar_ele_mesmo(self):
        """O banco recusa uma ligação de um chamado com ele próprio."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            DuplicateLink.objects.create(ticket=self.a, duplicate=self.a, confirmed_by=self.tech)

