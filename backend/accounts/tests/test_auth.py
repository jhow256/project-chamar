"""Testes de autenticação, sessão (JWT + cookie), bloqueio de login,
recuperação de senha, perfil e direitos do titular (LGPD).
"""

import unittest
from datetime import timedelta

from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from accounts.models import Consent, LoginAttempt, User
from core.tests_utils import SENHA_PADRAO, make_ticket, make_user
from tickets.models import Comment

LOGIN = "/api/v1/auth/login/"
REFRESH = "/api/v1/auth/refresh/"
LOGOUT = "/api/v1/auth/logout/"
RESET = "/api/v1/auth/password-reset/"
RESET_CONFIRM = "/api/v1/auth/password-reset/confirm/"
ME = "/api/v1/auth/me/"


class LoginTests(APITestCase):
    """Login por e-mail e senha."""

    def setUp(self):
        self.user = make_user(password=SENHA_PADRAO, email="maria@teste.local")

    def login(self, password=SENHA_PADRAO, email="maria@teste.local", client=None):
        return (client or self.client).post(LOGIN, {"email": email, "password": password}, format="json")

    def test_login_retorna_token_de_acesso_e_perfil(self):
        """Credenciais válidas retornam o token de acesso no corpo e os dados do perfil."""
        resp = self.login()
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data["access"])
        self.assertEqual(resp.data["user"]["email"], "maria@teste.local")
        self.assertNotIn("refresh", resp.data)

    def test_refresh_token_vai_em_cookie_httponly(self):
        """O refresh token é gravado em cookie HttpOnly, SameSite=Strict, restrito às rotas de auth."""
        cookie = self.login().cookies["refresh_token"]
        self.assertTrue(cookie.value)
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Strict")
        self.assertEqual(cookie["path"], "/api/v1/auth/")

    def test_login_emite_cookie_csrf(self):
        """O login garante o envio do cookie CSRF usado depois no refresh e no logout."""
        self.assertIn("csrftoken", self.login().cookies)

    def test_email_nao_diferencia_maiusculas(self):
        """O e-mail é comparado em minúsculas."""
        self.assertEqual(self.login(email="MARIA@Teste.Local").status_code, 200)

    def test_token_de_acesso_autentica_requisicoes(self):
        """O token de acesso recebido permite acessar rotas protegidas (Bearer)."""
        access = self.login().data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        self.assertEqual(self.client.get(ME).data["email"], "maria@teste.local")

    def test_senha_errada_retorna_401_com_tentativas_restantes(self):
        """Senha incorreta retorna 401 e informa quantas tentativas ainda restam."""
        resp = self.login(password="errada-123456")
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.data["erro"]["codigo"], "CREDENCIAIS_INVALIDAS")
        self.assertEqual(resp.data["erro"]["detalhes"]["tentativas_restantes"], 4)

    def test_usuario_inativo_nao_faz_login(self):
        """Usuários desativados recebem a mesma resposta de credenciais inválidas."""
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.login().status_code, 401)

    def test_email_inexistente_retorna_401(self):
        """Um e-mail não cadastrado recebe a mesma resposta genérica (401)."""
        self.assertEqual(self.login(email="ninguem@teste.local").status_code, 401)


@override_settings(LOGIN_MAX_ATTEMPTS=3, LOGIN_BLOCK_MINUTES=20)
class LoginBlockingTests(APITestCase):
    """Bloqueio temporário do IP após falhas consecutivas."""

    def setUp(self):
        self.user = make_user(password=SENHA_PADRAO, email="joao@teste.local")

    def login(self, password):
        return self.client.post(LOGIN, {"email": "joao@teste.local", "password": password}, format="json")

    def test_bloqueia_apos_o_limite_de_falhas(self):
        """Na 3ª falha (limite configurado) a resposta é 429 com o cabeçalho Retry-After."""
        self.assertEqual(self.login("errada-1").data["erro"]["detalhes"]["tentativas_restantes"], 2)
        self.assertEqual(self.login("errada-2").data["erro"]["detalhes"]["tentativas_restantes"], 1)
        resp = self.login("errada-3")
        self.assertEqual(resp.status_code, 429)
        self.assertEqual(resp.data["erro"]["codigo"], "LIMITE_EXCEDIDO")
        self.assertGreater(int(resp["Retry-After"]), 19 * 60)

    def test_ip_bloqueado_nao_entra_nem_com_a_senha_certa(self):
        """Durante o bloqueio, até a senha correta é recusada com 429."""
        for _ in range(3):
            self.login("errada")
        self.assertEqual(self.login(SENHA_PADRAO).status_code, 429)

    def test_tentativa_armazena_somente_hash_do_ip(self):
        """O controle grava apenas o hash SHA-256 (64 hex) do IP, nunca o IP em texto claro."""
        self.login("errada")
        attempt = LoginAttempt.objects.get()
        self.assertRegex(attempt.ip_hash, r"^[0-9a-f]{64}$")
        self.assertNotIn("127.0.0.1", attempt.ip_hash)
        self.assertEqual(attempt.failures, 1)

    def test_login_com_sucesso_zera_o_contador(self):
        """Um login bem-sucedido zera as falhas acumuladas do IP."""
        self.login("errada-1")
        self.login("errada-2")
        self.assertEqual(self.login(SENHA_PADRAO).status_code, 200)
        self.assertEqual(LoginAttempt.objects.get().failures, 0)
        # Depois de zerar, o usuário volta a ter todas as tentativas.
        self.assertEqual(self.login("errada-3").data["erro"]["detalhes"]["tentativas_restantes"], 2)

    def test_bloqueio_expirado_libera_o_ip(self):
        """Quando o prazo do bloqueio termina, o login volta a funcionar."""
        for _ in range(3):
            self.login("errada")
        LoginAttempt.objects.update(blocked_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.login(SENHA_PADRAO).status_code, 200)


class RefreshAndLogoutTests(APITestCase):
    """Renovação do token (com rotação) e logout, ambos protegidos por CSRF."""

    def setUp(self):
        make_user(password=SENHA_PADRAO, email="ana@teste.local")
        self.csrf_client = APIClient(enforce_csrf_checks=True)
        resp = self.csrf_client.post(LOGIN, {"email": "ana@teste.local", "password": SENHA_PADRAO}, format="json")
        self.access = resp.data["access"]
        self.old_refresh = resp.cookies["refresh_token"].value
        self.csrf = self.csrf_client.cookies["csrftoken"].value

    def test_refresh_sem_csrf_e_recusado(self):
        """Sem o cabeçalho X-CSRFToken, a renovação é recusada com 403."""
        resp = self.csrf_client.post(REFRESH)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["erro"]["codigo"], "CSRF_INVALIDO")

    def test_refresh_com_csrf_emite_novo_token_e_rotaciona_o_cookie(self):
        """Com CSRF válido, um novo access é emitido e o refresh do cookie é trocado."""
        resp = self.csrf_client.post(REFRESH, HTTP_X_CSRFTOKEN=self.csrf)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data["access"])
        self.assertNotEqual(resp.cookies["refresh_token"].value, self.old_refresh)

    def test_refresh_antigo_vai_para_a_blacklist(self):
        """Depois da rotação, o refresh token antigo não pode ser reutilizado (401)."""
        self.csrf_client.post(REFRESH, HTTP_X_CSRFTOKEN=self.csrf)
        self.csrf_client.cookies["refresh_token"] = self.old_refresh
        resp = self.csrf_client.post(REFRESH, HTTP_X_CSRFTOKEN=self.csrf)
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.data["erro"]["codigo"], "REFRESH_INVALIDO")

    def test_refresh_sem_cookie_retorna_401(self):
        """Sem o cookie de renovação, a resposta é 401."""
        resp = APIClient().post(REFRESH)
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.data["erro"]["codigo"], "REFRESH_AUSENTE")

    def test_logout_invalida_refresh_e_remove_cookie(self):
        """O logout retorna 204, apaga o cookie e coloca o refresh token na blacklist."""
        self.csrf_client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.access}")
        resp = self.csrf_client.post(LOGOUT, HTTP_X_CSRFTOKEN=self.csrf)
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(resp.cookies["refresh_token"].value, "")
        self.csrf_client.cookies["refresh_token"] = self.old_refresh
        self.assertEqual(self.csrf_client.post(REFRESH, HTTP_X_CSRFTOKEN=self.csrf).status_code, 401)

    def test_logout_sem_csrf_e_recusado(self):
        """O logout também exige o token CSRF (403)."""
        self.csrf_client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.access}")
        self.assertEqual(self.csrf_client.post(LOGOUT).status_code, 403)

    def test_logout_exige_autenticacao(self):
        """Sem token de acesso, o logout retorna 401."""
        self.assertEqual(APIClient().post(LOGOUT).status_code, 401)


class PasswordResetTests(APITestCase):
    """Recuperação de senha por token."""

    def setUp(self):
        cache.clear()  # zera o contador do limite de requisições entre os testes
        self.user = make_user(password=SENHA_PADRAO, email="carla@teste.local")

    def request_reset(self, email):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(RESET, {"email": email}, format="json")

    def test_resposta_identica_para_email_existente_ou_nao(self):
        """A mensagem é a mesma exista ou não o e-mail (evita enumeração de contas)."""
        existente = self.request_reset("carla@teste.local")
        inexistente = self.request_reset("fantasma@teste.local")
        self.assertEqual(existente.status_code, 200)
        self.assertEqual(existente.data, inexistente.data)

    def test_email_enviado_somente_para_conta_existente(self):
        """O e-mail com o token só é enviado quando a conta existe e está ativa."""
        self.request_reset("fantasma@teste.local")
        self.assertEqual(len(mail.outbox), 0)
        self.request_reset("carla@teste.local")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["carla@teste.local"])
        self.assertIn(str(self.user.pk), mail.outbox[0].body)

    def confirm(self, token, new_password="NovaSenha#2026xyz", user_id=None):
        return self.client.post(RESET_CONFIRM, {"user_id": str(user_id or self.user.pk), "token": token, "new_password": new_password}, format="json")

    def test_token_valido_redefine_a_senha(self):
        """Com um token válido, a nova senha passa a valer e a antiga deixa de valer."""
        resp = self.confirm(default_token_generator.make_token(self.user))
        self.assertEqual(resp.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("NovaSenha#2026xyz"))
        self.assertFalse(self.user.check_password(SENHA_PADRAO))

    def test_token_nao_pode_ser_reutilizado(self):
        """Depois que a senha muda, o mesmo token deixa de ser válido."""
        token = default_token_generator.make_token(self.user)
        self.confirm(token)
        self.assertEqual(self.confirm(token, "OutraSenha#2026abc").status_code, 400)

    def test_token_invalido_retorna_400(self):
        """Um token inválido é recusado com o código TOKEN_INVALIDO."""
        resp = self.confirm("token-falso")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["erro"]["codigo"], "TOKEN_INVALIDO")

    def test_senha_fraca_e_recusada(self):
        """A nova senha passa pelos validadores (mínimo de 10 caracteres, não numérica)."""
        resp = self.confirm(default_token_generator.make_token(self.user), new_password="12345")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("new_password", resp.data["erro"]["detalhes"])
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(SENHA_PADRAO))

    # Bug corrigido (accounts/views.py, password_reset e password_reset_confirm): o escopo
    # do limite é atribuído com `password_reset.throttle_scope = ...` dentro da
    # própria função. Esse atributo vai para o objeto-função e não para a classe
    # APIView gerada pelo @api_view, então o ScopedRateThrottle não encontra
    # escopo e nunca limita as requisições (o "3/hour" configurado não é aplicado).
    def test_limite_de_tres_pedidos_por_hora(self):
        """O 4º pedido de recuperação na mesma hora deve ser recusado com 429."""
        for _ in range(3):
            self.assertEqual(self.request_reset("carla@teste.local").status_code, 200)
        self.assertEqual(self.request_reset("carla@teste.local").status_code, 429)


class ProfileAndPrivacyTests(APITestCase):
    """Perfil do usuário logado e direitos do titular (LGPD)."""

    def setUp(self):
        self.user = make_user(name="Paula")
        self.client.force_authenticate(self.user)

    def test_usuario_altera_o_proprio_nome(self):
        """PATCH /auth/me/ permite corrigir o nome."""
        resp = self.client.patch(ME, {"name": "Paula Souza"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, "Paula Souza")

    def test_usuario_nao_altera_perfil_email_nem_setor(self):
        """role, e-mail e setor são somente leitura no perfil (sem elevação de privilégio)."""
        email, sector = self.user.email, self.user.sector_id
        self.client.patch(ME, {"role": "ADMIN", "email": "novo@teste.local", "sector": None}, format="json")
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, User.Role.COLLABORATOR)
        self.assertFalse(self.user.is_staff)
        self.assertEqual(self.user.email, email)
        self.assertEqual(self.user.sector_id, sector)

    def test_exportacao_de_dados_pessoais(self):
        """A exportação reúne perfil, consentimentos, chamados e comentários do próprio usuário."""
        ticket = make_ticket(self.user, title="Meu chamado")
        Comment.objects.create(ticket=ticket, author=self.user, text="Meu comentário")
        make_ticket(make_user(), title="Chamado de outra pessoa")
        Consent.objects.create(user=self.user, policy_version="1.0.0")
        resp = self.client.get("/api/v1/me/data-export/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["user"]["email"], self.user.email)
        self.assertEqual([t["title"] for t in resp.data["tickets"]], ["Meu chamado"])
        self.assertEqual(resp.data["comments"][0]["text"], "Meu comentário")
        self.assertEqual(resp.data["consents"][0]["policy_version"], "1.0.0")

    def test_registro_de_consentimento(self):
        """POST /privacy/consent/ registra a versão aceita da política e a data."""
        resp = self.client.post("/api/v1/privacy/consent/", {"policy_version": "1.0.0"}, format="json")
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(Consent.objects.filter(user=self.user, policy_version="1.0.0").exists())
        self.assertIsNotNone(resp.data["accepted_at"])

    def test_politica_de_privacidade_e_publica(self):
        """A política de privacidade pode ser lida sem login."""
        self.client.force_authenticate(None)
        resp = self.client.get("/api/v1/privacy/policy/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("version", resp.data)

    def test_rotas_de_perfil_exigem_login(self):
        """Perfil e exportação exigem autenticação (401)."""
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(ME).status_code, 401)
        self.assertEqual(self.client.get("/api/v1/me/data-export/").status_code, 401)


class UserModelRulesTests(TestCase):
    """Regras do modelo de usuário."""

    def test_superusuario_e_sempre_admin(self):
        """create_superuser gera um usuário ADMIN com acesso ao /admin."""
        su = User.objects.create_superuser("root@teste.local", SENHA_PADRAO, name="Root")
        self.assertEqual(su.role, User.Role.ADMIN)
        self.assertTrue(su.is_staff)

    def test_superusuario_com_outro_perfil_e_forcado_para_admin(self):
        """Mesmo se marcado com outro perfil, todo superusuário é salvo como ADMIN."""
        user = make_user(role=User.Role.COLLABORATOR, is_superuser=True)
        user.refresh_from_db()
        self.assertEqual(user.role, User.Role.ADMIN)

    def test_create_superuser_recusa_perfil_diferente_de_admin(self):
        """create_superuser com role diferente de ADMIN lança erro."""
        with self.assertRaises(ValueError):
            User.objects.create_superuser("x@teste.local", SENHA_PADRAO, name="X", role=User.Role.TECHNICIAN)

    def test_is_staff_somente_para_admin(self):
        """is_staff é derivado do perfil: técnicos e colaboradores nunca acessam o /admin."""
        tech = make_user(role=User.Role.TECHNICIAN, is_staff=True)
        self.assertFalse(tech.is_staff)
        admin = make_user(role=User.Role.ADMIN)
        self.assertTrue(admin.is_staff)
        admin.role = User.Role.TECHNICIAN
        admin.save(update_fields=["role"])
        admin.refresh_from_db()
        self.assertFalse(admin.is_staff)

    def test_email_e_normalizado_e_obrigatorio(self):
        """O e-mail é salvo em minúsculas e não pode ser vazio."""
        user = User.objects.create_user("Fulano@Teste.LOCAL", None, name="Fulano")
        self.assertEqual(user.email, "fulano@teste.local")
        with self.assertRaises(ValueError):
            User.objects.create_user("", None, name="Sem e-mail")

    def test_banco_rejeita_perfil_invalido(self):
        """A CheckConstraint do PostgreSQL recusa perfis fora da lista."""
        user = make_user()
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.filter(pk=user.pk).update(role="HACKER")

    def test_senha_e_armazenada_com_argon2(self):
        """A senha nunca é salva em texto puro: o hash usa o algoritmo Argon2."""
        user = make_user(password=SENHA_PADRAO)
        self.assertTrue(user.password.startswith("argon2$"))
        self.assertNotIn(SENHA_PADRAO, user.password)

