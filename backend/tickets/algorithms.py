"""Estruturas de dados usadas na triagem dos chamados.

- TicketPriorityQueue: fila de prioridade sobre um heap binário (módulo
  heapq), usada para montar a fila de atendimento.
- UnionFind: conjuntos disjuntos com compressão de caminho e união por
  tamanho, usados para agrupar chamados confirmados como duplicados.
- find_duplicate_candidates: sugere pares de chamados parecidos pela semelhança
  de texto (coeficiente de Jaccard). As sugestões nunca são confirmadas
  automaticamente; a confirmação é sempre feita por um técnico.

O módulo não depende do Django, para que os algoritmos possam ser testados
e explicados de forma isolada.
"""

import heapq
import re
import unicodedata
from collections import defaultdict
from itertools import combinations

# Peso de cada prioridade final: quanto maior, mais urgente.
PRIORITY_WEIGHT = {"CRITICA": 4, "ALTA": 3, "MEDIA": 2, "BAIXA": 1}
# Status em que o chamado não precisa mais de atendimento. Esses chamados vão
# para o fim da fila e não podem ser marcados como duplicados.
FINISHED_STATUSES = frozenset({"RESOLVIDO", "FECHADO", "CANCELADO"})


def queue_key(ticket_id, priority, status, created_at):
    """Chave de ordenação da fila: quanto menor a tupla, mais cedo o chamado é atendido.

    Critérios, nesta ordem:
    1. chamados que ainda precisam de atendimento vêm antes dos finalizados;
    2. prioridade mais alta primeiro (o peso entra negativo porque o heap é de mínimo);
    3. na mesma prioridade, o chamado mais recente primeiro, conforme o relatório de algoritmos;
    4. o ID desempata, deixando a ordem sempre determinística.
    """
    return (status in FINISHED_STATUSES, -PRIORITY_WEIGHT.get(priority, 0), -created_at.timestamp(), -ticket_id)


class TicketPriorityQueue:
    """Fila de prioridade de chamados implementada com heap de mínimo.

    Cada item do heap é a tupla (chave, ID do chamado), e o topo guarda sempre
    o chamado mais prioritário. Custos:
    - from_rows: monta o heap com heapify em O(n);
    - peek: consulta o topo em O(1);
    - push e pop: inserem e removem em O(log n).
    """

    def __init__(self):
        """Cria uma fila vazia."""
        self._heap = []

    @classmethod
    def from_rows(cls, rows):
        """Monta a fila a partir de tuplas (id, prioridade, status, data de criação)."""
        queue = cls()
        queue._heap = [(queue_key(*row), row[0]) for row in rows]
        heapq.heapify(queue._heap)
        return queue

    def push(self, ticket_id, priority, status, created_at):
        """Insere um chamado na fila."""
        heapq.heappush(self._heap, (queue_key(ticket_id, priority, status, created_at), ticket_id))

    def peek(self):
        """Retorna o ID do chamado mais prioritário sem removê-lo."""
        return self._heap[0][1]

    def pop(self):
        """Remove e retorna o ID do chamado mais prioritário."""
        return heapq.heappop(self._heap)[1]

    def take(self, limit):
        """Remove e retorna até `limit` IDs, do mais para o menos prioritário (O(k log n))."""
        return [self.pop() for _ in range(min(limit, len(self._heap)))]

    def __len__(self):
        """Quantidade de chamados ainda na fila."""
        return len(self._heap)


class UnionFind:
    """Conjuntos disjuntos (Union-Find) com compressão de caminho e união por tamanho.

    Cada chamado começa sozinho no próprio grupo. union(a, b) junta os grupos
    de a e b, e find(x) devolve o representante (raiz) do grupo de x. Com as
    duas otimizações, o custo amortizado de cada operação é O(α(n)), na
    prática constante.
    """

    def __init__(self):
        """Cria a estrutura vazia."""
        self._parent = {}
        self._size = {}

    def add(self, item):
        """Inclui o item como um grupo de um elemento, se ele ainda não existir."""
        if item not in self._parent:
            self._parent[item] = item
            self._size[item] = 1

    def find(self, item):
        """Retorna a raiz do grupo do item, comprimindo o caminho percorrido."""
        self.add(item)
        root = item
        while self._parent[root] != root:
            root = self._parent[root]
        # Compressão de caminho: cada nó visitado passa a apontar direto para a
        # raiz, o que encurta as próximas buscas.
        while self._parent[item] != root:
            next_item = self._parent[item]
            self._parent[item] = root
            item = next_item
        return root

    def union(self, a, b):
        """Junta os grupos de a e b. Retorna False se eles já estavam no mesmo grupo."""
        root_a, root_b = self.find(a), self.find(b)
        if root_a == root_b:
            return False
        # União por tamanho: a raiz do grupo menor passa a apontar para a do maior,
        # o que mantém as árvores baixas.
        if self._size[root_a] < self._size[root_b]:
            root_a, root_b = root_b, root_a
        self._parent[root_b] = root_a
        self._size[root_a] += self._size[root_b]
        return True

    def connected(self, a, b):
        """Indica se a e b estão no mesmo grupo, sem incluir itens desconhecidos."""
        if a == b:
            return True
        if a not in self._parent or b not in self._parent:
            return False
        return self.find(a) == self.find(b)

    def groups(self, min_size=2):
        """Lista os grupos com pelo menos `min_size` itens, cada um com os itens em ordem crescente."""
        members = defaultdict(list)
        for item in self._parent:
            members[self.find(item)].append(item)
        return [sorted(group) for group in members.values() if len(group) >= min_size]


# Palavras muito frequentes em português, que não ajudam a diferenciar
# chamados. Ficam sem acento porque o texto é normalizado antes da comparação.
STOPWORDS = frozenset("""
    ainda algum alguma apos aqui ate bem boa bom cada com como dia das dos ela elas ele eles entre essa esse
    esta estao estava este estou favor foi hoje isso isto mais meu meus minha minhas muito nao nas nem nos
    noite obrigada obrigado onde para pela pelas pelo pelos por porque quando que sao sem ser seu seus sua
    suas tambem tarde tem ter toda todas todo todos uma umas uns vez
""".split())


def normalize_words(text):
    """Converte o texto em um conjunto de palavras comparáveis.

    Passa para minúsculas, remove acentos, separa letras e números e descarta
    palavras com menos de 3 caracteres e palavras muito comuns.
    """
    decomposed = unicodedata.normalize("NFKD", (text or "").lower())
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return {word for word in re.findall(r"[a-z0-9]+", without_accents) if len(word) >= 3 and word not in STOPWORDS}


def jaccard(words_a, words_b):
    """Coeficiente de Jaccard: palavras em comum divididas pelo total de palavras distintas."""
    if not words_a or not words_b:
        return 0.0
    return len(words_a & words_b) / len(words_a | words_b)


def find_duplicate_candidates(documents, min_score, skip_pair=None):
    """Sugere pares de chamados com textos parecidos.

    Parâmetros:
    - documents: pares (ID do chamado, texto com título e descrição);
    - min_score: semelhança mínima (0 a 1) para o par ser sugerido;
    - skip_pair: função opcional que recebe dois IDs e retorna True para
      ignorar o par (por exemplo, chamados já agrupados como duplicados).

    Um índice invertido (palavra -> chamados que a contêm) faz com que só
    sejam comparados chamados com ao menos uma palavra em comum. Retorna
    tuplas (ID menor, ID maior, semelhança, palavras em comum), da maior
    para a menor semelhança.
    """
    words = {ticket_id: normalize_words(text) for ticket_id, text in documents}
    index = defaultdict(set)
    for ticket_id, ticket_words in words.items():
        for word in ticket_words:
            index[word].add(ticket_id)
    pairs = set()
    for ticket_ids in index.values():
        pairs.update(combinations(sorted(ticket_ids), 2))
    results = []
    for first, second in pairs:
        if skip_pair and skip_pair(first, second):
            continue
        score = jaccard(words[first], words[second])
        if score >= min_score:
            results.append((first, second, score, sorted(words[first] & words[second])))
    # Maior semelhança primeiro; no empate, os pares com chamados mais recentes (IDs maiores).
    results.sort(key=lambda item: (-item[2], -item[1], -item[0]))
    return results
