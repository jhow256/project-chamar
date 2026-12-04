"""Testes dos componentes compartilhados: verificação de saúde, formato
padronizado de erros e permissões por perfil.
"""

from django.test import RequestFactory, SimpleTestCase
from rest_framework.test import APITestCase

from core.permissions import IsAdmin, IsTechnician
from core.tests_utils import make_ticket, make_user


class HealthTests(APITestCase):
    """Endpoint /api/v1/health/."""

    def test_health_publico_retorna_200(self):
        """A verificação de saúde é pública e confirma API e banco funcionando."""
        resp = self.client.get("/api/v1/health/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, {"status": "ok", "banco": "ok"})


class ErrorFormatTests(APITestCase):
    """Formato padrão {"erro": {"codigo", "mensagem", "detalhes"}}."""

    def assertErro(self, resp, status, codigo):
        self.assertEqual(resp.status_code, status)
        self.assertEqual(set(resp.data), {"erro"})
        self.assertEqual(set(resp.data["erro"]), {"codigo", "mensagem", "detalhes"})
        self.assertEqual(resp.data["erro"]["codigo"], codigo)
        self.assertTrue(resp.data["erro"]["mensagem"])

    def test_erro_401(self):
        """Requisição sem autenticação: código NAO_AUTENTICADO."""
        self.assertErro(self.client.get("/api/v1/tickets/"), 401, "NAO_AUTENTICADO")

    def test_erro_403(self):
        """Acesso negado por perfil: código PERMISSAO_NEGADA."""
        self.client.force_authenticate(make_user())
        self.assertErro(self.client.get("/api/v1/dashboard/summary/"), 403, "PERMISSAO_NEGADA")

    def test_erro_404(self):
        """Recurso inexistente: código NAO_ENCONTRADO."""
        self.client.force_authenticate(make_user())
        self.assertErro(self.client.get("/api/v1/tickets/999999/"), 404, "NAO_ENCONTRADO")

    def test_erro_400_traz_erros_por_campo(self):
        """Dados inválidos: código DADOS_INVALIDOS com os erros de cada campo em detalhes."""
        self.client.force_authenticate(make_user())
        resp = self.client.post("/api/v1/tickets/", {}, format="json")
        self.assertErro(resp, 400, "DADOS_INVALIDOS")
        self.assertIn("title", resp.data["erro"]["detalhes"])

    def test_erro_409(self):
        """Conflito com o estado do recurso: código CONFLITO."""
        user = make_user()
        ticket = make_ticket(user)
        self.client.force_authenticate(user)
        resp = self.client.post(f"/api/v1/tickets/{ticket.pk}/status/", {"status": "FECHADO"}, format="json")
        self.assertErro(resp, 409, "CONFLITO")


class _FakeUser:
    """Usuário mínimo (sem banco) para testar as classes de permissão."""

    is_authenticated = True

    def __init__(self, role, is_superuser=False):
        self.role = role
        self.is_superuser = is_superuser


class PermissionClassTests(SimpleTestCase):
    """Classes IsTechnician e IsAdmin."""

    def check(self, permission, user):
        request = RequestFactory().get("/")
        request.user = user
        return permission().has_permission(request, None)

    def test_is_technician(self):
        """IsTechnician libera TECNICO, ADMIN e superusuário; nega COLABORADOR."""
        self.assertTrue(self.check(IsTechnician, _FakeUser("TECNICO")))
        self.assertTrue(self.check(IsTechnician, _FakeUser("ADMIN")))
        self.assertTrue(self.check(IsTechnician, _FakeUser("COLABORADOR", is_superuser=True)))
        self.assertFalse(self.check(IsTechnician, _FakeUser("COLABORADOR")))

    def test_is_admin(self):
        """IsAdmin libera apenas ADMIN e superusuário."""
        self.assertTrue(self.check(IsAdmin, _FakeUser("ADMIN")))
        self.assertTrue(self.check(IsAdmin, _FakeUser("TECNICO", is_superuser=True)))
        self.assertFalse(self.check(IsAdmin, _FakeUser("TECNICO")))
        self.assertFalse(self.check(IsAdmin, _FakeUser("COLABORADOR")))
