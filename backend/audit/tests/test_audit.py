"""Testes da trilha de auditoria: registro das ações, pseudonimização do IP
(LGPD), imutabilidade dos registros e acesso restrito à consulta.
"""

import hashlib
import json

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.test import override_settings
from rest_framework.test import APITestCase

from audit.models import AuditLog
from core.tests_utils import SENHA_PADRAO, make_category, make_user


def expected_hash(ip):
    """Calcula o hash esperado de um IP com o mesmo salt usado pela aplicação."""
    return hashlib.sha256(f"{settings.AUDIT_IP_SALT}:{ip}".encode()).hexdigest()


class AuditRecordTests(APITestCase):
    """Registro de eventos e tratamento do IP."""

    def setUp(self):
        self.user = make_user(password=SENHA_PADRAO, email="auditado@teste.local")

    def login(self, **extra):
        return self.client.post("/api/v1/auth/login/", {"email": "auditado@teste.local", "password": SENHA_PADRAO}, format="json", **extra)

    def test_login_gera_log_com_hash_do_ip(self):
        """O login cria um AuditLog LOGIN com o hash SHA-256 (64 hex) do IP."""
        self.login()
        log = AuditLog.objects.get(action="LOGIN")
        self.assertRegex(log.ip_hash, r"^[0-9a-f]{64}$")
        self.assertEqual(log.ip_hash, expected_hash("127.0.0.1"))

    # Observação: este teste revelou que o evento LOGIN era gravado sem usuário
    # (request.user ainda é anônimo no login); o defeito foi corrigido.
    def test_log_de_login_identifica_o_usuario(self):
        """O evento LOGIN registra qual usuário se autenticou."""
        self.login()
        self.assertEqual(AuditLog.objects.get(action="LOGIN").user, self.user)

    def test_redefinicao_de_senha_identifica_o_usuario(self):
        """O evento PASSWORD_RESET_COMPLETED registra o titular da conta."""
        token = default_token_generator.make_token(self.user)
        self.client.post("/api/v1/auth/password-reset/confirm/", {"user_id": str(self.user.pk), "token": token, "new_password": "NovaSenha#2026xyz"}, format="json")
        self.assertEqual(AuditLog.objects.get(action="PASSWORD_RESET_COMPLETED").user, self.user)

    def test_ip_em_texto_claro_nunca_e_gravado(self):
        """Nenhum campo do registro de auditoria contém o IP em texto claro."""
        self.login()
        self.client.post("/api/v1/auth/login/", {"email": "auditado@teste.local", "password": "errada-123"}, format="json")
        for log in AuditLog.objects.all():
            conteudo = json.dumps([log.action, log.resource, log.ip_hash, log.details])
            self.assertNotIn("127.0.0.1", conteudo)

    def test_falha_de_login_e_registrada_sem_usuario(self):
        """Tentativas com falha são registradas como anônimas, com as tentativas restantes."""
        self.client.post("/api/v1/auth/login/", {"email": "auditado@teste.local", "password": "errada-123"}, format="json")
        log = AuditLog.objects.get(action="LOGIN_FAILED")
        self.assertIsNone(log.user)
        self.assertIn("tentativas_restantes", log.details)

    def test_x_forwarded_for_ignorado_sem_proxy_confiavel(self):
        """Sem TRUST_X_FORWARDED_FOR, o cabeçalho X-Forwarded-For não altera o IP considerado."""
        self.login(HTTP_X_FORWARDED_FOR="203.0.113.9")
        self.assertEqual(AuditLog.objects.get(action="LOGIN").ip_hash, expected_hash("127.0.0.1"))

    @override_settings(TRUST_X_FORWARDED_FOR=True)
    def test_x_forwarded_for_usado_atras_de_proxy(self):
        """Com proxy confiável, o primeiro IP do X-Forwarded-For é o do cliente."""
        self.login(HTTP_X_FORWARDED_FOR="203.0.113.9, 10.0.0.1")
        self.assertEqual(AuditLog.objects.get(action="LOGIN").ip_hash, expected_hash("203.0.113.9"))

    def test_acoes_de_negocio_sao_auditadas(self):
        """Criar um chamado gera um log TICKET_CREATED apontando para o recurso."""
        self.client.force_authenticate(self.user)
        resp = self.client.post("/api/v1/tickets/", {"title": "Rede lenta", "description": "A rede do setor está muito lenta.", "urgency_perceived": "MEDIA", "category": make_category().pk}, format="json")
        self.assertTrue(AuditLog.objects.filter(action="TICKET_CREATED", resource=f"ticket:{resp.data['id']}", user=self.user).exists())


class AuditImmutabilityTests(APITestCase):
    """Os registros de auditoria não podem ser alterados nem excluídos."""

    def setUp(self):
        self.log = AuditLog.objects.create(action="TESTE", resource="x:1")

    def test_log_nao_pode_ser_alterado(self):
        """save() em um registro existente lança erro."""
        self.log.action = "ADULTERADO"
        with self.assertRaises(ValueError):
            self.log.save()
        self.log.refresh_from_db()
        self.assertEqual(self.log.action, "TESTE")

    def test_log_nao_pode_ser_excluido(self):
        """delete() em um registro lança erro."""
        with self.assertRaises(ValueError):
            self.log.delete()
        self.assertTrue(AuditLog.objects.filter(pk=self.log.pk).exists())


class AuditApiTests(APITestCase):
    """Consulta dos logs em /api/v1/audit/logs/."""

    URL = "/api/v1/audit/logs/"

    def setUp(self):
        AuditLog.objects.create(action="LOGIN", resource="auth")
        AuditLog.objects.create(action="LOGOUT", resource="auth")

    def test_admin_consulta_os_logs(self):
        """O administrador lista os logs com ação, recurso e hash do IP, sem e-mail nem IP em claro."""
        self.client.force_authenticate(make_user(role="ADMIN"))
        resp = self.client.get(self.URL)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["count"], 2)
        campos = set(resp.data["results"][0])
        self.assertTrue({"id", "user_id", "action", "resource", "ip_hash", "details", "created_at"} <= campos)
        self.assertFalse(campos & {"email", "ip", "ip_address"})

    def test_filtro_por_acao(self):
        """?action= filtra os logs pelo código da ação."""
        self.client.force_authenticate(make_user(role="ADMIN"))
        resp = self.client.get(self.URL, {"action": "LOGOUT"})
        self.assertEqual([r["action"] for r in resp.data["results"]], ["LOGOUT"])

    def test_tecnico_e_colaborador_nao_acessam(self):
        """Somente administradores consultam a auditoria (403 para os demais)."""
        for role in ("TECNICO", "COLABORADOR"):
            with self.subTest(role=role):
                self.client.force_authenticate(make_user(role=role))
                self.assertEqual(self.client.get(self.URL).status_code, 403)

    def test_api_de_auditoria_e_somente_leitura(self):
        """Nem o administrador pode criar ou apagar logs pela API (405)."""
        self.client.force_authenticate(make_user(role="ADMIN"))
        self.assertEqual(self.client.post(self.URL, {"action": "FALSO", "resource": "x"}, format="json").status_code, 405)
        log_id = AuditLog.objects.first().pk
        self.assertEqual(self.client.delete(f"{self.URL}{log_id}/").status_code, 405)
