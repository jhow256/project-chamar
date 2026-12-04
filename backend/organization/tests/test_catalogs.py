"""Testes dos catálogos (setores, tipos de equipamento e categorias de chamado).

Regras comuns: leitura para qualquer usuário logado, escrita apenas para
técnicos e administradores, nomes únicos e nenhuma exclusão pela API.
"""

from rest_framework.test import APITestCase

from audit.models import AuditLog
from core.tests_utils import make_category, make_equipment_type, make_sector, make_user

# (rota, função que cria um item, prefixo da ação de auditoria)
CATALOGOS = [
    ("/api/v1/sectors/", make_sector, "SECTOR"),
    ("/api/v1/equipment-types/", make_equipment_type, "EQUIPMENT_TYPE"),
    ("/api/v1/categories/", make_category, "CATEGORY"),
]


class CatalogPermissionTests(APITestCase):
    """Permissões de leitura e escrita nos catálogos."""

    def test_qualquer_usuario_logado_le_os_catalogos(self):
        """Colaboradores podem listar e detalhar setores, equipamentos e categorias."""
        self.client.force_authenticate(make_user())
        for url, factory, _ in CATALOGOS:
            with self.subTest(url=url):
                item = factory()
                self.assertEqual(self.client.get(url).status_code, 200)
                self.assertEqual(self.client.get(f"{url}{item.pk}/").status_code, 200)

    def test_anonimo_nao_le_os_catalogos(self):
        """Sem login, a leitura é negada (401)."""
        for url, _, _ in CATALOGOS:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 401)

    def test_colaborador_nao_cria_nem_edita(self):
        """Colaboradores recebem 403 ao tentar criar ou editar itens."""
        self.client.force_authenticate(make_user())
        for url, factory, _ in CATALOGOS:
            with self.subTest(url=url):
                item = factory()
                self.assertEqual(self.client.post(url, {"name": "Novo"}, format="json").status_code, 403)
                self.assertEqual(self.client.patch(f"{url}{item.pk}/", {"active": False}, format="json").status_code, 403)

    def test_tecnico_cria_e_edita_com_auditoria(self):
        """Técnicos criam (201) e desativam (200) itens, e cada ação é auditada."""
        self.client.force_authenticate(make_user(role="TECNICO"))
        for url, _, prefixo in CATALOGOS:
            with self.subTest(url=url):
                resp = self.client.post(url, {"name": f"Item {prefixo}"}, format="json")
                self.assertEqual(resp.status_code, 201)
                self.assertTrue(resp.data["active"])
                resp = self.client.patch(f"{url}{resp.data['id']}/", {"active": False}, format="json")
                self.assertEqual(resp.status_code, 200)
                self.assertFalse(resp.data["active"])
                self.assertTrue(AuditLog.objects.filter(action=f"{prefixo}_CREATED").exists())
                self.assertTrue(AuditLog.objects.filter(action=f"{prefixo}_UPDATED").exists())

    def test_admin_tambem_pode_escrever(self):
        """Administradores têm as mesmas permissões de escrita dos técnicos."""
        self.client.force_authenticate(make_user(role="ADMIN"))
        for url, _, prefixo in CATALOGOS:
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, {"name": f"Admin {prefixo}"}, format="json").status_code, 201)


class CatalogRulesTests(APITestCase):
    """Regras de integridade dos catálogos."""

    def setUp(self):
        self.client.force_authenticate(make_user(role="ADMIN"))

    def test_exclusao_nao_e_permitida(self):
        """DELETE retorna 405: itens em uso são apenas desativados."""
        for url, factory, _ in CATALOGOS:
            with self.subTest(url=url):
                item = factory()
                self.assertEqual(self.client.delete(f"{url}{item.pk}/").status_code, 405)
                self.assertEqual(self.client.get(f"{url}{item.pk}/").status_code, 200)

    def test_nomes_sao_unicos(self):
        """Não é possível cadastrar dois itens com o mesmo nome (400)."""
        for url, factory, _ in CATALOGOS:
            with self.subTest(url=url):
                factory(name="Duplicado")
                self.assertEqual(self.client.post(url, {"name": "Duplicado"}, format="json").status_code, 400)

    def test_nome_e_obrigatorio(self):
        """O nome é obrigatório na criação."""
        for url, _, _ in CATALOGOS:
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, {}, format="json").status_code, 400)

    def test_listagem_em_ordem_alfabetica(self):
        """Os itens são listados em ordem alfabética pelo nome."""
        make_sector(name="Zeladoria")
        make_sector(name="Almoxarifado")
        nomes = [s["name"] for s in self.client.get("/api/v1/sectors/").data["results"]]
        self.assertEqual(nomes, sorted(nomes))
