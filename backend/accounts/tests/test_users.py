"""Testes da gestão de usuários (rota /api/v1/users/, restrita a administradores)
e da listagem de técnicos usada na atribuição de chamados.
"""

import logging
import unittest
from unittest import mock

from rest_framework.test import APITestCase

from accounts.models import User
from audit.models import AuditLog
from core.tests_utils import SENHA_PADRAO, make_sector, make_user

URL = "/api/v1/users/"


class UserViewSetPermissionTests(APITestCase):
    """Somente administradores gerenciam usuários."""

    def setUp(self):
        self.admin = make_user(role="ADMIN")

    def test_admin_lista_usuarios(self):
        """O administrador consegue listar os usuários."""
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(URL).status_code, 200)

    def test_tecnico_e_colaborador_recebem_403(self):
        """Técnicos e colaboradores não acessam a gestão de usuários."""
        for role in ("TECNICO", "COLABORADOR"):
            with self.subTest(role=role):
                self.client.force_authenticate(make_user(role=role))
                self.assertEqual(self.client.get(URL).status_code, 403)
                self.assertEqual(self.client.post(URL, {}, format="json").status_code, 403)

    def test_superusuario_tem_acesso(self):
        """Superusuários sempre têm acesso de administrador."""
        su = User.objects.create_superuser("su@teste.local", SENHA_PADRAO, name="Super")
        self.client.force_authenticate(su)
        self.assertEqual(self.client.get(URL).status_code, 200)


class UserManagementTests(APITestCase):
    """Criação, edição e anonimização de usuários."""

    def setUp(self):
        self.admin = make_user(role="ADMIN")
        self.sector = make_sector()
        self.client.force_authenticate(self.admin)

    def payload(self, **kw):
        data = {"email": "  Novo.Usuario@Teste.LOCAL ", "name": "Novo Usuário", "role": "COLABORADOR", "sector": self.sector.pk, "password": "SenhaSegura#2026", "is_active": True}
        data.update(kw)
        return data

    def test_cria_usuario_com_senha_em_argon2(self):
        """A senha do novo usuário é gravada com hash Argon2 e nunca aparece na resposta."""
        resp = self.client.post(URL, self.payload(), format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertNotIn("password", resp.data)
        user = User.objects.get(pk=resp.data["id"])
        self.assertEqual(user.email, "novo.usuario@teste.local")
        self.assertTrue(user.password.startswith("argon2$"))
        self.assertTrue(user.check_password("SenhaSegura#2026"))

    def test_senha_fraca_e_recusada(self):
        """Senhas curtas ou apenas numéricas são recusadas (400)."""
        for senha in ("curta", "1234567890123"):
            with self.subTest(senha=senha):
                self.assertEqual(self.client.post(URL, self.payload(password=senha), format="json").status_code, 400)

    def test_setor_inativo_e_recusado(self):
        """Não é possível vincular o usuário a um setor desativado."""
        inativo = make_sector(active=False)
        resp = self.client.post(URL, self.payload(sector=inativo.pk), format="json")
        self.assertEqual(resp.status_code, 400)

    def test_email_duplicado_e_recusado(self):
        """O e-mail é único no sistema (400 ao repetir um e-mail já cadastrado)."""
        self.client.post(URL, self.payload(email="repetido@teste.local"), format="json")
        self.assertEqual(self.client.post(URL, self.payload(email="repetido@teste.local"), format="json").status_code, 400)

    # Bug corrigido (accounts/serializers.py, UserSerializer.validate_email): o validador
    # de unicidade do DRF roda ANTES de validate_email converter o e-mail para
    # minúsculas. Um e-mail já cadastrado enviado com outra capitalização passa
    # pela validação e estoura a restrição única no banco (IntegrityError),
    # resultando em erro 500 em vez de 400.
    def test_email_duplicado_com_maiusculas_retorna_400(self):
        """Repetir um e-mail existente variando maiúsculas/minúsculas deve retornar 400 (não 500)."""
        self.client.post(URL, self.payload(email="repetido@teste.local"), format="json")
        self.client.raise_request_exception = False
        # Silencia o log do erro 500 esperado enquanto o defeito existir.
        with mock.patch.object(logging.getLogger("django.request"), "disabled", True):
            resp = self.client.post(URL, self.payload(email="Repetido@Teste.local"), format="json")
        self.assertEqual(resp.status_code, 400)

    def test_is_staff_nao_e_definido_pelo_cliente(self):
        """is_staff é somente leitura e segue o perfil (ADMIN => True)."""
        resp = self.client.post(URL, self.payload(is_staff=True), format="json")
        self.assertFalse(resp.data["is_staff"])
        resp = self.client.patch(f"{URL}{resp.data['id']}/", {"role": "ADMIN"}, format="json")
        self.assertTrue(resp.data["is_staff"])

    def test_alteracao_auditada_sem_registrar_a_senha(self):
        """A edição gera log USER_UPDATED com os campos alterados, mas nunca a senha."""
        user = make_user()
        self.client.patch(f"{URL}{user.pk}/", {"name": "Outro Nome", "password": "OutraSenha#2026"}, format="json")
        log = AuditLog.objects.get(action="USER_UPDATED")
        self.assertEqual(log.details["campos"], ["name"])
        user.refresh_from_db()
        self.assertTrue(user.check_password("OutraSenha#2026"))

    def test_delete_nao_e_permitido(self):
        """Usuários não são excluídos pela API (405): devem ser desativados."""
        user = make_user()
        self.assertEqual(self.client.delete(f"{URL}{user.pk}/").status_code, 405)
        self.assertTrue(User.objects.filter(pk=user.pk).exists())

    def test_filtro_por_perfil(self):
        """?role= filtra os usuários pelo perfil."""
        make_user(role="TECNICO")
        resp = self.client.get(URL, {"role": "TECNICO"})
        self.assertTrue(all(u["role"] == "TECNICO" for u in resp.data["results"]))
        self.assertEqual(resp.data["count"], 1)

    def test_anonimizar_exige_usuario_inativo(self):
        """Usuários ativos não podem ser anonimizados (400)."""
        user = make_user()
        self.assertEqual(self.client.post(f"{URL}{user.pk}/anonymize/").status_code, 400)
        user.refresh_from_db()
        self.assertIsNone(user.anonymized_at)

    def test_anonimizacao_remove_dados_pessoais(self):
        """A anonimização troca nome e e-mail, remove o setor e invalida a senha."""
        user = make_user(password=SENHA_PADRAO, name="Fulano de Tal", email="fulano@teste.local", is_active=False)
        resp = self.client.post(f"{URL}{user.pk}/anonymize/")
        self.assertEqual(resp.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.name, "Usuário anonimizado")
        self.assertRegex(user.email, r"^anonimizado-[0-9a-f]{64}@invalid\.local$")
        self.assertIsNone(user.sector)
        self.assertIsNotNone(user.anonymized_at)
        self.assertFalse(user.has_usable_password())
        self.assertTrue(AuditLog.objects.filter(action="USER_ANONYMIZED", resource=f"user:{user.pk}").exists())


class TechniciansEndpointTests(APITestCase):
    """Rota /api/v1/technicians/."""

    def test_lista_apenas_tecnicos_ativos_com_dados_minimos(self):
        """Retorna somente técnicos ativos, ordenados por nome, apenas com ID e nome."""
        b = make_user(role="TECNICO", name="Bruno")
        a = make_user(role="TECNICO", name="Alice")
        make_user(role="TECNICO", name="Inativo", is_active=False)
        make_user(role="ADMIN", name="Admin")
        self.client.force_authenticate(a)
        resp = self.client.get("/api/v1/technicians/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, [{"id": str(a.pk), "name": "Alice"}, {"id": str(b.pk), "name": "Bruno"}])

    def test_colaborador_nao_acessa(self):
        """Colaboradores não podem listar os técnicos (403)."""
        self.client.force_authenticate(make_user())
        self.assertEqual(self.client.get("/api/v1/technicians/").status_code, 403)
