"""Testes unitários das estruturas de dados da triagem (tickets/algorithms.py).

O módulo não depende do banco de dados, por isso os testes usam
SimpleTestCase: são rápidos e verificam apenas a lógica dos algoritmos
(fila de prioridade com heap, Union-Find e similaridade de Jaccard).
"""

from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from tickets.algorithms import (
    TicketPriorityQueue,
    UnionFind,
    find_duplicate_candidates,
    jaccard,
    normalize_words,
    queue_key,
)

# Data de referência fixa, para que os testes sejam determinísticos.
BASE = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)


class TicketPriorityQueueTests(SimpleTestCase):
    """Fila de prioridade (heap de mínimo) usada na fila de atendimento."""

    def test_chamados_abertos_vem_antes_dos_finalizados(self):
        """Um chamado finalizado nunca passa à frente de um que ainda precisa de atendimento."""
        queue = TicketPriorityQueue.from_rows([
            (1, "CRITICA", "RESOLVIDO", BASE),
            (2, "BAIXA", "ABERTO", BASE - timedelta(days=30)),
            (3, "CRITICA", "CANCELADO", BASE),
            (4, "ALTA", "FECHADO", BASE),
        ])
        self.assertEqual(queue.pop(), 2)

    def test_prioridade_mais_alta_primeiro(self):
        """Entre chamados ativos, a ordem segue o peso: Crítica, Alta, Média, Baixa."""
        queue = TicketPriorityQueue.from_rows([
            (1, "BAIXA", "ABERTO", BASE),
            (2, "MEDIA", "ABERTO", BASE),
            (3, "CRITICA", "EM_ATENDIMENTO", BASE),
            (4, "ALTA", "AGUARDANDO_USUARIO", BASE),
        ])
        self.assertEqual(queue.take(4), [3, 4, 2, 1])

    def test_empate_de_prioridade_mais_recente_primeiro(self):
        """Na mesma prioridade, o chamado criado mais recentemente vem primeiro."""
        queue = TicketPriorityQueue.from_rows([
            (1, "ALTA", "ABERTO", BASE - timedelta(hours=2)),
            (2, "ALTA", "ABERTO", BASE),
            (3, "ALTA", "ABERTO", BASE - timedelta(hours=1)),
        ])
        self.assertEqual(queue.take(3), [2, 3, 1])

    def test_empate_total_desempata_pelo_maior_id(self):
        """Com mesma prioridade e mesma data, o ID maior vem primeiro (ordem determinística)."""
        queue = TicketPriorityQueue.from_rows([(5, "MEDIA", "ABERTO", BASE), (9, "MEDIA", "ABERTO", BASE)])
        self.assertEqual(queue.take(2), [9, 5])

    def test_take_respeita_o_limite_e_o_tamanho_da_fila(self):
        """take(k) remove no máximo k itens e nunca mais do que a fila possui."""
        queue = TicketPriorityQueue.from_rows([(i, "MEDIA", "ABERTO", BASE + timedelta(minutes=i)) for i in range(1, 6)])
        self.assertEqual(len(queue.take(2)), 2)
        self.assertEqual(len(queue), 3)
        self.assertEqual(len(queue.take(10)), 3)
        self.assertEqual(len(queue), 0)

    def test_peek_nao_remove_o_topo(self):
        """peek() consulta o chamado mais prioritário sem retirá-lo da fila."""
        queue = TicketPriorityQueue()
        queue.push(1, "BAIXA", "ABERTO", BASE)
        queue.push(2, "CRITICA", "ABERTO", BASE)
        self.assertEqual(queue.peek(), 2)
        self.assertEqual(len(queue), 2)
        self.assertEqual(queue.pop(), 2)
        self.assertEqual(queue.peek(), 1)

    def test_push_mantem_a_ordem_do_heap(self):
        """Inserções sucessivas com push mantêm a mesma ordem que from_rows."""
        rows = [(1, "BAIXA", "ABERTO", BASE), (2, "ALTA", "RESOLVIDO", BASE), (3, "ALTA", "ABERTO", BASE)]
        queue = TicketPriorityQueue()
        for row in rows:
            queue.push(*row)
        self.assertEqual(queue.take(3), TicketPriorityQueue.from_rows(rows).take(3))
        self.assertEqual(queue.take(3), [])

    def test_prioridade_desconhecida_fica_atras_das_conhecidas(self):
        """Uma prioridade fora do dicionário recebe peso 0 e fica depois de BAIXA."""
        self.assertLess(queue_key(1, "BAIXA", "ABERTO", BASE), queue_key(2, "INEXISTENTE", "ABERTO", BASE))


class UnionFindTests(SimpleTestCase):
    """Conjuntos disjuntos usados para agrupar chamados duplicados."""

    def test_union_une_grupos_e_informa_se_houve_mudanca(self):
        """union retorna True ao juntar grupos distintos e False se já estavam juntos."""
        uf = UnionFind()
        self.assertTrue(uf.union(1, 2))
        self.assertFalse(uf.union(2, 1))
        self.assertTrue(uf.connected(1, 2))

    def test_conexao_transitiva(self):
        """Se a-b e b-c estão ligados, então a e c pertencem ao mesmo grupo."""
        uf = UnionFind()
        uf.union(1, 2)
        uf.union(2, 3)
        self.assertTrue(uf.connected(1, 3))
        self.assertFalse(uf.connected(1, 4))

    def test_connected_nao_inclui_itens_desconhecidos(self):
        """connected com itens inexistentes retorna False sem adicioná-los à estrutura."""
        uf = UnionFind()
        uf.union(1, 2)
        self.assertFalse(uf.connected(1, 99))
        self.assertTrue(uf.connected(99, 99))
        self.assertEqual(uf.groups(min_size=1), [[1, 2]])

    def test_groups_lista_somente_grupos_com_tamanho_minimo(self):
        """groups() devolve grupos ordenados internamente e ignora itens isolados."""
        uf = UnionFind()
        uf.union(5, 3)
        uf.union(3, 9)
        uf.union(7, 8)
        uf.add(42)
        grupos = sorted(uf.groups())
        self.assertEqual(grupos, [[3, 5, 9], [7, 8]])
        self.assertIn([42], uf.groups(min_size=1))

    def test_compressao_de_caminho_aponta_direto_para_a_raiz(self):
        """Após find, todos os nós do caminho apontam diretamente para a raiz."""
        uf = UnionFind()
        # Monta manualmente uma cadeia 4 -> 3 -> 2 -> 1 para observar a compressão.
        for item in (1, 2, 3, 4):
            uf.add(item)
        uf._parent.update({2: 1, 3: 2, 4: 3})
        self.assertEqual(uf.find(4), 1)
        self.assertEqual(uf._parent[4], 1)
        self.assertEqual(uf._parent[3], 1)
        self.assertEqual(uf._parent[2], 1)

    def test_uniao_por_tamanho_mantem_raiz_do_grupo_maior(self):
        """Ao unir grupos de tamanhos diferentes, a raiz do maior continua sendo a raiz."""
        uf = UnionFind()
        uf.union(1, 2)
        uf.union(1, 3)
        raiz = uf.find(1)
        uf.union(10, raiz)  # 10 é um grupo de um elemento
        self.assertEqual(uf.find(10), raiz)


class TextSimilarityTests(SimpleTestCase):
    """Normalização de texto e coeficiente de Jaccard."""

    def test_normalize_remove_acentos_e_maiusculas(self):
        """Palavras são comparadas sem acentos e em minúsculas."""
        self.assertEqual(normalize_words("IMPRESSÃO Configuração"), {"impressao", "configuracao"})

    def test_normalize_descarta_stopwords_e_palavras_curtas(self):
        """Palavras com menos de 3 letras e palavras muito comuns são descartadas."""
        self.assertEqual(normalize_words("A impressora não está com o papel de hoje"), {"impressora", "papel"})

    def test_normalize_aceita_texto_vazio_ou_nulo(self):
        """Texto vazio ou None resulta em conjunto vazio, sem erro."""
        self.assertEqual(normalize_words(""), set())
        self.assertEqual(normalize_words(None), set())

    def test_normalize_separa_letras_e_numeros(self):
        """Pontuação separa as palavras e números com 3+ dígitos são mantidos."""
        self.assertEqual(normalize_words("erro-404, sala 203!"), {"erro", "404", "sala", "203"})

    def test_jaccard_calcula_intersecao_sobre_uniao(self):
        """Jaccard = |A ∩ B| / |A ∪ B|."""
        self.assertAlmostEqual(jaccard({"a", "b", "c"}, {"b", "c", "d"}), 0.5)
        self.assertEqual(jaccard({"x"}, {"x"}), 1.0)
        self.assertEqual(jaccard({"x"}, {"y"}), 0.0)

    def test_jaccard_com_conjunto_vazio_e_zero(self):
        """Se um dos conjuntos é vazio, a semelhança é 0 (evita divisão por zero)."""
        self.assertEqual(jaccard(set(), {"a"}), 0.0)
        self.assertEqual(jaccard(set(), set()), 0.0)


class DuplicateCandidatesTests(SimpleTestCase):
    """Sugestão de pares de chamados possivelmente duplicados."""

    DOCS = [
        (1, "Impressora do financeiro não imprime"),
        (2, "Impressora financeiro parou e não imprime"),
        (3, "Senha do e-mail expirou"),
        (4, "Senha e-mail expirada"),
    ]

    def test_sugere_pares_parecidos_acima_do_limite(self):
        """Pares com semelhança >= min_score são sugeridos com as palavras em comum."""
        pares = find_duplicate_candidates(self.DOCS, 0.5)
        ids = [(a, b) for a, b, _score, _comum in pares]
        self.assertIn((1, 2), ids)
        self.assertNotIn((1, 3), ids)
        primeiro = next(p for p in pares if p[:2] == (1, 2))
        self.assertEqual(primeiro[3], ["financeiro", "impressora", "imprime"])

    def test_limite_minimo_filtra_pares_pouco_parecidos(self):
        """Com min_score = 1, apenas textos com exatamente as mesmas palavras são sugeridos."""
        docs = [(1, "rede caiu no bloco"), (2, "bloco rede caiu"), (3, "rede lenta bloco")]
        pares = find_duplicate_candidates(docs, 1.0)
        self.assertEqual([(a, b) for a, b, *_ in pares], [(1, 2)])

    def test_par_e_retornado_com_menor_id_primeiro(self):
        """Cada par é retornado como (ID menor, ID maior)."""
        pares = find_duplicate_candidates([(7, "monitor piscando tela"), (3, "monitor piscando tela")], 0.5)
        self.assertEqual(pares[0][:2], (3, 7))

    def test_skip_pair_ignora_pares_ja_agrupados(self):
        """A função skip_pair permite ignorar pares (ex.: já confirmados como duplicados)."""
        pares = find_duplicate_candidates(self.DOCS, 0.3, skip_pair=lambda a, b: (a, b) == (1, 2))
        self.assertNotIn((1, 2), [p[:2] for p in pares])
        self.assertIn((3, 4), [p[:2] for p in pares])

    def test_ordenacao_por_semelhanca_e_depois_por_ids_maiores(self):
        """Resultados vêm da maior para a menor semelhança; no empate, pares mais recentes primeiro."""
        docs = [
            (1, "teclado quebrado mesa"),
            (2, "teclado quebrado mesa"),  # par (1,2) com semelhança 1.0
            (3, "mouse sem fio parado"),
            (4, "mouse sem fio parado"),  # par (3,4) com semelhança 1.0, IDs maiores
            (5, "teclado quebrado cadeira"),  # semelhança 0.5 com 1 e 2
        ]
        pares = find_duplicate_candidates(docs, 0.4)
        self.assertEqual([p[:2] for p in pares[:2]], [(3, 4), (1, 2)])
        scores = [p[2] for p in pares]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_textos_sem_palavras_em_comum_nao_sao_comparados(self):
        """Sem nenhuma palavra em comum (índice invertido), nenhum par é gerado."""
        self.assertEqual(find_duplicate_candidates([(1, "monitor"), (2, "teclado")], 0.0), [])
