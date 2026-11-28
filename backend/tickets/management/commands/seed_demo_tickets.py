"""Comando que gera chamados de exemplo para o dashboard e as telas de chamados.

Uso:
    python manage.py seed_demo_tickets             # cria os exemplos, se ainda não existirem
    python manage.py seed_demo_tickets --recriar   # apaga os exemplos e gera de novo, com datas atuais
    python manage.py seed_demo_tickets --remover   # apaga os exemplos e os solicitantes de exemplo

Os chamados ficam espalhados pelos últimos 120 dias, em horário de expediente, com datas
relativas ao dia em que o comando roda. Cada um segue o fluxo real do sistema: abertura,
triagem da prioridade, atribuição a um técnico, espera pelo usuário, resolução com
solução, avaliação e fechamento (pelo técnico ou automático após 5 dias). O histórico e
os comentários acompanham cada etapa. Três grupos de chamados recentes têm textos
parecidos, para aparecerem nas sugestões de duplicidade, e um par já vem confirmado.

Os solicitantes são usuários de exemplo (e-mail @demo.chamar.local, sem senha, em vários
setores) e o colaborador inicial do seed. Cada chamado de exemplo leva a marca
"dados_de_exemplo" no primeiro registro do histórico: --recriar e --remover apagam apenas
esses chamados e o que estiver ligado a eles.
"""

import os
import random
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import ProtectedError, Q
from django.utils import timezone

from accounts.models import User
from organization.models import EquipmentType, Sector
from tickets.models import Attachment, Category, Comment, DuplicateLink, Ticket, TicketHistory

# Marca gravada nos detalhes do primeiro registro do histórico de cada chamado de exemplo.
DEMO_MARK = "dados_de_exemplo"
# Domínio dos e-mails dos solicitantes de exemplo.
DEMO_EMAIL_DOMAIN = "@demo.chamar.local"
# Período coberto e semente fixa: a distribuição se repete a cada execução.
DAYS_BACK = 120
RANDOM_SEED = 2026
# Mesmo prazo do comando close_resolved.
AUTO_CLOSE_DAYS = 5
# Níveis de prioridade, do menor para o maior.
LEVELS = ["BAIXA", "MEDIA", "ALTA", "CRITICA"]
# Faixas (mínimo, máximo) por prioridade: primeira resposta em minutos e resolução em horas.
FIRST_RESPONSE_MINUTES = {"CRITICA": (5, 30), "ALTA": (10, 120), "MEDIA": (20, 300), "BAIXA": (60, 900)}
RESOLUTION_HOURS = {"CRITICA": (0.5, 6), "ALTA": (2, 24), "MEDIA": (4, 72), "BAIXA": (8, 120)}
# Peso de escolha de cada técnico (em ordem alfabética), para a carga variar entre eles.
TECHNICIAN_WEIGHTS = [5, 4, 4, 3, 3, 2, 2, 1, 1]
ONE_SECOND = timedelta(seconds=1)

# Solicitantes de exemplo: (nome, início do e-mail, setor, peso na escolha).
# Os três primeiros dividem a DIAF, por causa do grupo de chamados sobre a mesma impressora.
DEMO_REQUESTERS = [
    ("Ana Paula Ferreira", "ana.ferreira", "DIAF", 5),
    ("Bruno Henrique Lima", "bruno.lima", "DIAF", 4),
    ("Carla Mendes", "carla.mendes", "DIAF", 3),
    ("Daniel Oliveira", "daniel.oliveira", "GEAT", 5),
    ("Eduarda Costa", "eduarda.costa", "DPLA", 4),
    ("Fábio Nascimento", "fabio.nascimento", "GPLAN", 3),
    ("Gabriela Rocha", "gabriela.rocha", "PROJUR", 3),
    ("Henrique Batista", "henrique.batista", "ARQUIVO", 2),
    ("Isabela Martins", "isabela.martins", "OUVIDORIA", 2),
    ("João Pedro Alves", "joao.alves", "CONTROLADORIA", 2),
    ("Larissa Cardoso", "larissa.cardoso", "GGP", 3),
    ("Marcos Vinícius Souza", "marcos.souza", "GFAP", 2),
    ("Natália Ribeiro", "natalia.ribeiro", "ASCOOM", 2),
    ("Otávio Pires", "otavio.pires", "REPROGRAFIA", 1),
    ("Patrícia Gomes", "patricia.gomes", "PRESID", 1),
    ("Rafaela Teixeira", "rafaela.teixeira", "GCA", 2),
]
# Peso do colaborador inicial do seed, para a tela "Meus chamados" dele também ter exemplos.
COLLABORATOR_WEIGHT = 3


@dataclass(frozen=True)
class Scenario:
    """Modelo de chamado: classificação, prioridade típica, frequência e textos."""

    category: str
    equipment: str
    priority: str
    weight: int
    title: str
    description: str
    solution: str


SCENARIOS = [
    Scenario("Hardware", "COMPUTADOR", "ALTA", 3, "Computador não liga",
             "O computador da minha mesa não liga desde cedo. A luz do botão não acende e já testei em outra tomada.",
             "Fonte de alimentação com defeito. Fonte substituída e computador testado com o usuário."),
    Scenario("Hardware", "COMPUTADOR", "MEDIA", 4, "Computador muito lento",
             "Desde a semana passada o computador leva vários minutos para abrir o navegador e as planilhas.",
             "Disco quase cheio e muitos programas iniciando com o sistema. Feita a limpeza, desativados os itens de inicialização e agendada a troca do HD por SSD."),
    Scenario("Hardware", "COMPUTADOR", "ALTA", 2, "Computador reiniciando sozinho",
             "O computador reinicia sozinho algumas vezes por dia, principalmente quando abro mais de um sistema.",
             "Superaquecimento por acúmulo de poeira. Feita a limpeza interna e a troca da pasta térmica."),
    Scenario("Hardware", "COMPUTADOR", "BAIXA", 3, "Teclado com teclas falhando",
             "Algumas teclas do teclado só funcionam se eu apertar com força, principalmente o Enter.",
             "Teclado substituído por um novo do estoque."),
    Scenario("Hardware", "COMPUTADOR", "BAIXA", 2, "Mouse parou de funcionar",
             "O mouse não responde mais, mesmo trocando de porta USB.",
             "Mouse com defeito substituído."),
    Scenario("Hardware", "MONITOR", "ALTA", 2, "Monitor sem imagem",
             "O computador liga, mas o monitor fica com a tela preta e a luz piscando.",
             "Cabo de vídeo com mau contato. Cabo HDMI substituído."),
    Scenario("Hardware", "MONITOR", "MEDIA", 1, "Monitor piscando",
             "A tela do monitor fica piscando e às vezes aparecem listras coloridas.",
             "Monitor com defeito. Instalado um monitor reserva e o antigo foi enviado para a garantia."),
    Scenario("Hardware", "IMPRESSORA", "MEDIA", 5, "Impressora não imprime",
             "Mando imprimir e o documento fica parado na fila; a impressora não faz nada.",
             "Serviço de impressão travado e driver desatualizado. Fila limpa, driver reinstalado e impressão testada."),
    Scenario("Hardware", "IMPRESSORA", "MEDIA", 3, "Papel atolando na impressora",
             "A impressora do corredor atola papel quase toda vez que imprimo frente e verso.",
             "Rolete de tração gasto. Peça substituída e impressora calibrada."),
    Scenario("Hardware", "IMPRESSORA", "BAIXA", 2, "Impressão saindo com manchas",
             "As folhas saem com uma faixa cinza no meio e manchas de toner.",
             "Cilindro desgastado. Cilindro e toner substituídos."),
    Scenario("Hardware", "IMPRESSORA", "ALTA", 1, "Plotter não imprime plantas em A0",
             "A plotter não aceita o arquivo da planta em A0 e mostra erro de memória.",
             "Arquivo enviado em resolução muito alta. Driver configurado para processar a imagem no computador e firmware da plotter atualizado."),
    Scenario("Hardware", "SCANNER", "MEDIA", 2, "Scanner não salva na pasta da rede",
             "O scanner digitaliza, mas o arquivo não aparece na pasta compartilhada do setor.",
             "Senha da conta de digitalização expirada. Credencial atualizada no scanner."),
    Scenario("Hardware", "NOBREAK", "MEDIA", 1, "Nobreak apitando sem parar",
             "O nobreak da minha mesa começou a apitar e está com a luz vermelha acesa.",
             "Bateria no fim da vida útil. Bateria do nobreak substituída."),
    Scenario("Hardware", "NOTEBOOK", "MEDIA", 1, "Notebook não carrega a bateria",
             "O notebook só funciona na tomada; quando tiro o carregador ele desliga.",
             "Bateria viciada. Instalada uma bateria nova."),
    Scenario("Hardware", "PROJETOR", "ALTA", 1, "Projetor da sala de reunião não liga",
             "Temos reunião hoje à tarde e o projetor não liga, nem pelo controle nem pelo botão.",
             "Lâmpada queimada. Lâmpada substituída e projetor testado na sala."),
    Scenario("Hardware", "PONTO ELETRÔNICO", "ALTA", 1, "Relógio de ponto não reconhece a digital",
             "O relógio de ponto da entrada não reconhece a digital de vários servidores desde ontem.",
             "Sensor biométrico sujo e relógio com horário errado. Feita a limpeza do sensor e a sincronização do horário."),
    Scenario("Rede e Internet", "SWITCH", "ALTA", 4, "Sem internet no computador",
             "O computador mostra o ícone de rede com um X e não abre nenhum site.",
             "Cabo de rede danificado embaixo da mesa. Cabo substituído e conexão testada."),
    Scenario("Rede e Internet", "SWITCH", "ALTA", 3, "Internet lenta no setor",
             "A internet está muito lenta para todo o setor e os sistemas demoram para carregar.",
             "Porta do switch do andar com defeito, operando em velocidade reduzida. Equipamentos remanejados para outra porta."),
    Scenario("Rede e Internet", "ROTEADOR", "MEDIA", 2, "Wi-Fi instável no auditório",
             "O Wi-Fi do auditório desconecta os notebooks durante as apresentações.",
             "Ponto de acesso com firmware antigo e canal congestionado. Firmware atualizado e canal alterado."),
    Scenario("Rede e Internet", "SWITCH", "BAIXA", 2, "Ponto de rede sem sinal",
             "Mudei de mesa e o ponto de rede da parede não funciona.",
             "O ponto não estava ligado ao switch. Feita a conexão no rack e o ponto foi identificado."),
    Scenario("Rede e Internet", "SERVIDOR", "ALTA", 1, "Pasta da rede muito lenta",
             "Abrir arquivos da pasta compartilhada está demorando muito para todos do setor.",
             "Servidor de arquivos com o disco quase cheio. Espaço liberado e expansão do disco agendada."),
    Scenario("Acesso e Senhas", "NENHUM", "ALTA", 4, "Senha do computador expirada",
             "Ao entrar no computador aparece que minha senha expirou e não consigo trocar.",
             "Senha redefinida no domínio e usuário orientado a cadastrar uma nova senha."),
    Scenario("Acesso e Senhas", "NENHUM", "ALTA", 3, "Usuário de rede bloqueado",
             "Errei a senha algumas vezes e agora meu usuário de rede está bloqueado.",
             "Conta desbloqueada no domínio e senha temporária entregue ao usuário."),
    Scenario("Acesso e Senhas", "NENHUM", "MEDIA", 2, "Criar acesso para novo servidor",
             "Um novo servidor começa no setor na segunda-feira e precisa de usuário de rede, e-mail e acesso aos sistemas.",
             "Criados o usuário de rede, a caixa de e-mail e os acessos aos sistemas autorizados pela chefia."),
    Scenario("Acesso e Senhas", "NENHUM", "BAIXA", 2, "Acesso à pasta compartilhada do setor",
             "Preciso de permissão para editar os arquivos da pasta de projetos do setor.",
             "Usuário incluído no grupo de acesso da pasta, com autorização da chefia."),
    Scenario("Sistemas", "SISTEMAS", "CRITICA", 2, "Erro ao emitir alvará no sistema",
             "Ao gerar o alvará, o sistema mostra uma mensagem de erro e não gera o PDF.",
             "Certificado do servidor de relatórios vencido. Certificado renovado e emissão testada com o usuário."),
    Scenario("Sistemas", "SISTEMAS", "MEDIA", 2, "Sistema não salva o processo",
             "Preencho todos os campos do processo, clico em salvar e nada acontece.",
             "Navegador com arquivos antigos em cache após a atualização do sistema. Cache limpo e navegador atualizado."),
    Scenario("Sistemas", "SISTEMAS", "MEDIA", 1, "Relatório do sistema saindo em branco",
             "O relatório mensal do sistema sai com as páginas em branco.",
             "Filtro de datas do relatório com formato incorreto. Configuração ajustada e relatório gerado novamente."),
    Scenario("Sistemas", "SISTEMAS", "ALTA", 1, "Sistema de fiscalização lento",
             "O sistema de fiscalização demora mais de um minuto para abrir cada auto de infração.",
             "Consulta do sistema sem índice após a última atualização. Índice recriado e desempenho normalizado."),
    Scenario("E-mail", "EMAIL", "MEDIA", 3, "Caixa de e-mail cheia",
             "Recebo aviso de que a caixa de e-mail está cheia e não chegam novas mensagens.",
             "Mensagens antigas arquivadas e cota da caixa ajustada."),
    Scenario("E-mail", "EMAIL", "ALTA", 1, "Não recebo e-mails de fora",
             "E-mails enviados por pessoas de fora da prefeitura não chegam na minha caixa.",
             "Remetentes bloqueados pelo filtro antispam. Regra ajustada e mensagens liberadas."),
    Scenario("E-mail", "EMAIL", "BAIXA", 2, "Configurar e-mail institucional no celular",
             "Gostaria de configurar o e-mail institucional no meu celular.",
             "Aplicativo de e-mail configurado no celular e envio e recebimento testados."),
    Scenario("Telefonia", "TELEFONE", "MEDIA", 2, "Ramal sem tom de discagem",
             "O telefone do meu ramal está mudo, sem tom para discar.",
             "Cabo do aparelho rompido. Cabo substituído e ramal testado."),
    Scenario("Telefonia", "TELEFONE", "BAIXA", 1, "Transferir ramal para outra sala",
             "O setor mudou de sala e precisamos transferir o ramal para a nova mesa.",
             "Ramal reprogramado na central telefônica para o novo ponto."),
    Scenario("Software", "COMPUTADOR", "BAIXA", 2, "Instalar o QGIS",
             "Preciso do QGIS instalado no meu computador para trabalhar com os mapas do plano diretor.",
             "QGIS instalado na versão homologada, com os complementos básicos configurados."),
    Scenario("Software", "COMPUTADOR", "ALTA", 2, "AutoCAD fecha ao abrir",
             "O AutoCAD fecha sozinho logo depois de abrir.",
             "Servidor de licenças não configurado no computador. Configuração corrigida e programa testado."),
    Scenario("Software", "COMPUTADOR", "MEDIA", 3, "Office pedindo ativação",
             "O Word e o Excel mostram uma faixa pedindo a ativação do produto.",
             "Office reativado com a licença institucional."),
    Scenario("Software", "COMPUTADOR", "BAIXA", 2, "PDF não abre no computador",
             "Os arquivos PDF não abrem; aparece uma janela pedindo para escolher um programa.",
             "Leitor de PDF instalado e definido como padrão."),
    Scenario("Outros", "NENHUM", "BAIXA", 1, "Mudar computador de lugar",
             "Vamos reorganizar o setor e preciso mudar o computador e o telefone de lugar.",
             "Equipamentos remanejados e testados no novo ponto."),
    Scenario("Outros", "PROJETOR", "BAIXA", 1, "Projetor para evento no auditório",
             "Precisamos de um projetor e caixa de som para um evento no auditório na sexta-feira.",
             "Equipamentos instalados no auditório e testados antes do evento."),
]

# Grupos de chamados recentes com textos parecidos, para as sugestões de duplicidade.
# Cada chamado: (título, descrição, solicitante, horas atrás, status atual).
# O primeiro par do primeiro grupo já vem confirmado como duplicado.
SIMILAR_GROUPS = [
    (Scenario("Hardware", "IMPRESSORA", "ALTA", 0, "", "", ""), [
        ("Impressora do 2º andar não imprime",
         "A impressora do 2º andar não imprime. Os documentos ficam parados na fila de impressão.", "ana.ferreira", 27, "EM_ATENDIMENTO"),
        ("Impressora do 2º andar não está imprimindo",
         "Os documentos ficam parados na fila de impressão e a impressora do 2º andar não imprime.", "bruno.lima", 25, "ABERTO"),
        ("Fila da impressora do 2º andar travada",
         "A fila de impressão da impressora do 2º andar está travada e os documentos não saem.", "carla.mendes", 6, "ABERTO"),
    ]),
    (Scenario("Sistemas", "SISTEMAS", "CRITICA", 0, "", "", ""), [
        ("Sistema de protocolo fora do ar",
         "O sistema de protocolo não abre e mostra uma página de erro para todos do setor.", "daniel.oliveira", 3, "EM_ATENDIMENTO"),
        ("Sistema de protocolo não abre",
         "O sistema de protocolo não abre aqui também, aparece página de erro.", "eduarda.costa", 2.5, "ABERTO"),
    ]),
    (Scenario("Rede e Internet", "ROTEADOR", "MEDIA", 0, "", "", ""), [
        ("Wi-Fi caindo na sala de reunião",
         "O Wi-Fi da sala de reunião cai a cada poucos minutos durante as videoconferências.", "gabriela.rocha", 50, "EM_ATENDIMENTO"),
        ("Wi-Fi da sala de reunião caindo",
         "Durante as videoconferências o Wi-Fi da sala de reunião cai toda hora.", "larissa.cardoso", 30, "ABERTO"),
    ]),
]

# Mensagens usadas nos comentários.
GREETINGS = [
    "Bom dia! Já estou verificando o seu chamado.",
    "Recebido. Vou passar no setor ainda hoje para olhar.",
    "Olá! Assumi o chamado e já estou analisando.",
    "Estou a caminho do setor para verificar.",
    "Chamado recebido, vou acessar o computador remotamente.",
]
# Pergunta do técnico que deixa o chamado aguardando o usuário e a resposta do solicitante.
QUESTIONS = [
    ("Consegue me informar o número de patrimônio do equipamento?", "O patrimônio está na etiqueta lateral: 004512."),
    ("Qual o melhor horário para eu passar na sua sala?", "Estou na sala o dia todo, pode vir quando puder."),
    ("O problema acontece em outro computador também?", "Testei no computador de um colega e lá funciona normalmente."),
    ("Pode me dizer a mensagem de erro exata que aparece?", "Aparece \"Não foi possível conectar ao servidor\"."),
    ("Preciso da autorização da chefia do setor para seguir. Pode encaminhar?", "A chefia já autorizou por e-mail."),
]
FOLLOW_UPS = [
    "Alguma previsão de atendimento?",
    "Reforçando: estou sem conseguir trabalhar.",
    "Esqueci de dizer: o problema começou depois da queda de energia de ontem.",
]
THANKS = [
    "Funcionou, muito obrigado!",
    "Agora está tudo certo, obrigada pela ajuda.",
    "Resolvido, obrigado pelo atendimento rápido.",
    "Testei aqui e está funcionando.",
]
CANCEL_MESSAGES = [
    "Consegui resolver sozinho, pode cancelar.",
    "Abri o chamado por engano, pode cancelar.",
    "Voltou a funcionar, não precisa mais.",
]


@dataclass
class TicketSpec:
    """Dados sorteados de um chamado, antes de simular o atendimento."""

    created_at: datetime
    scenario: Scenario
    title: str
    description: str
    requester: User
    technician: User
    triage_technician: User
    priority: str
    urgency: str
    cancel: bool = False
    # Status em que o chamado deve parar: "ABERTO" ou "EM_ATENDIMENTO" nos grupos de chamados
    # parecidos e "AGUARDANDO_USUARIO" em alguns chamados recentes; vazio nos demais.
    forced_status: str = ""
    # "principal" ou "duplicado" no par que já vem confirmado como duplicado.
    duplicate_role: str = ""


@dataclass
class TicketPlan:
    """Resultado da simulação: estado atual do chamado, histórico e comentários até agora."""

    status: str = "ABERTO"
    priority: str = "MEDIA"
    technician: User | None = None
    resolved_at: datetime | None = None
    solution: str = ""
    rating: int | None = None
    # Itens (quando, status anterior, status novo, autor, detalhes).
    history: list = field(default_factory=list)
    # Itens (quando, autor, texto).
    comments: list = field(default_factory=list)

    def log(self, when, new_status, actor, details=None):
        """Registra um evento no histórico e atualiza o status atual."""
        self.history.append((when, self.status, new_status, actor, details or {}))
        self.status = new_status


def simulate(spec, rng, now):
    """Simula o atendimento do chamado, da abertura até `now`, seguindo as regras de status do sistema."""
    plan = TicketPlan()
    requester, technician, created = spec.requester, spec.technician, spec.created_at
    # Abertura: como na API, a prioridade final começa como MEDIA até a triagem.
    plan.history.append((created, "", "ABERTO", requester, {"urgencia_percebida": spec.urgency, "prioridade_final": "MEDIA", DEMO_MARK: True}))

    def reclassify(when, actor):
        """Triagem: o técnico define a prioridade final, registrada como campo alterado."""
        if spec.priority != "MEDIA":
            plan.log(when, plan.status, actor, {"campos_alterados": {"prioridade": {"anterior": "MEDIA", "novo": spec.priority}}})
            plan.priority = spec.priority

    # Cancelado pelo próprio solicitante antes do atendimento.
    if spec.cancel:
        cancel_at = created + timedelta(hours=rng.uniform(0.5, 20))
        if cancel_at <= now:
            plan.comments.append((cancel_at - timedelta(minutes=1), requester, rng.choice(CANCEL_MESSAGES)))
            plan.log(cancel_at, "CANCELADO", requester)
        return plan

    first_response = created + timedelta(minutes=rng.uniform(*FIRST_RESPONSE_MINUTES[spec.priority]))
    if spec.forced_status == "EM_ATENDIMENTO":
        first_response = min(first_response, created + timedelta(minutes=40))
    attended = spec.forced_status != "ABERTO" and first_response <= now
    # Quando a primeira resposta demora, o solicitante às vezes cobra pelo comentário.
    queue_hours = ((first_response if attended else now) - created).total_seconds() / 3600
    if queue_hours > 2 and rng.random() < 0.25:
        plan.comments.append((created + timedelta(hours=rng.uniform(1, queue_hours - 0.2)), requester, rng.choice(FOLLOW_UPS)))

    if not attended:
        # Ainda na fila; um técnico pode já ter feito a triagem da prioridade.
        triage_at = created + timedelta(minutes=rng.uniform(10, 60))
        if triage_at <= now and rng.random() < 0.7:
            reclassify(triage_at, spec.triage_technician)
        return plan

    # Triagem, atribuição e início do atendimento (como na ação assign da API).
    reclassify(first_response, technician)
    plan.log(first_response + ONE_SECOND, "ABERTO", technician, {"atribuicao": {"anterior": None, "novo": str(technician.id)}})
    plan.log(first_response + 2 * ONE_SECOND, "EM_ATENDIMENTO", technician)
    plan.technician = technician
    if rng.random() < 0.6:
        plan.comments.append((first_response + timedelta(minutes=rng.uniform(1, 5)), technician, rng.choice(GREETINGS)))
    if spec.forced_status == "EM_ATENDIMENTO":
        return plan
    if spec.forced_status == "AGUARDANDO_USUARIO":
        # O técnico pediu uma informação e o solicitante ainda não respondeu.
        wait_at = min(first_response + timedelta(minutes=rng.uniform(20, 90)), now - timedelta(minutes=5))
        plan.comments.append((wait_at, technician, rng.choice(QUESTIONS)[0]))
        plan.log(wait_at + ONE_SECOND, "AGUARDANDO_USUARIO", technician)
        return plan

    duration = timedelta(hours=rng.uniform(*RESOLUTION_HOURS[spec.priority]))
    if rng.random() < 0.07:
        duration *= 4  # alguns chamados demoram bem mais (peça, fornecedor, autorização etc.)
    resolve_at = first_response + duration
    if rng.random() < 0.22:
        # O técnico precisa de uma informação e o chamado fica aguardando o usuário.
        wait_at = first_response + duration * 0.3
        reply_at = wait_at + timedelta(hours=rng.uniform(1, 30))
        resolve_at = reply_at + duration * 0.7
        question, answer = rng.choice(QUESTIONS)
        if wait_at > now:
            return plan
        plan.comments.append((wait_at, technician, question))
        plan.log(wait_at + ONE_SECOND, "AGUARDANDO_USUARIO", technician)
        if reply_at > now:
            return plan
        # A resposta do solicitante devolve o chamado para atendimento, como na API.
        plan.comments.append((reply_at, requester, answer))
        plan.log(reply_at + ONE_SECOND, "EM_ATENDIMENTO", requester)
    if resolve_at > now:
        return plan

    plan.log(resolve_at, "RESOLVIDO", technician)
    plan.resolved_at, plan.solution = resolve_at, spec.scenario.solution
    last_activity = resolve_at
    if rng.random() < 0.4:
        thanks_at = resolve_at + timedelta(hours=rng.uniform(0.5, 24))
        if thanks_at <= now:
            plan.comments.append((thanks_at, requester, rng.choice(THANKS)))
            last_activity = thanks_at
    rate_at = resolve_at + timedelta(hours=rng.uniform(1, 36)) if rng.random() < 0.65 else None
    rating = rng.choices([1, 2, 3, 4, 5], weights=[2, 5, 12, 31, 50])[0]
    # Fechamento pelo técnico ou automático, depois de 5 dias sem interação (close_resolved).
    if rng.random() < 0.2:
        close_at, close_details = last_activity + timedelta(hours=rng.uniform(20, 70)), {}
    else:
        close_at = last_activity + timedelta(days=AUTO_CLOSE_DAYS, hours=rng.uniform(1, 10))
        close_details = {"automatico": True, "dias_sem_interacao": AUTO_CLOSE_DAYS}
    # A avaliação pode vir antes ou depois do fechamento.
    steps = [(when, kind) for when, kind in ((rate_at, "avaliacao"), (close_at, "fechamento")) if when and when <= now]
    for when, kind in sorted(steps):
        if kind == "fechamento":
            plan.log(when, "FECHADO", technician, close_details)
        else:
            plan.rating = rating
            plan.log(when, plan.status, requester, {"avaliacao": rating})
    return plan


class DemoTicketBuilder:
    """Sorteia, simula e grava os chamados de exemplo."""

    def __init__(self, requesters, technicians, categories, equipment):
        """Recebe os solicitantes com seus pesos, os técnicos e os catálogos já carregados."""
        self.rng = random.Random(RANDOM_SEED)
        self.now = timezone.now()
        self.requesters = [user for user, _ in requesters]
        self.requester_weights = [weight for _, weight in requesters]
        self.by_email = {user.email.split("@")[0]: user for user in self.requesters}
        self.technicians = technicians
        self.technician_weights = [TECHNICIAN_WEIGHTS[i] if i < len(TECHNICIAN_WEIGHTS) else 1 for i in range(len(technicians))]
        self.categories = categories
        self.equipment = equipment

    def build(self):
        """Gera e grava todos os chamados; devolve os chamados e as quantidades de comentários e de histórico."""
        specs = sorted([*self.daily_specs(), *self.similar_specs()], key=lambda spec: spec.created_at)
        tickets, history_rows, comment_rows, linked = [], [], [], {}
        # Grava em ordem cronológica, para a numeração CH-AAAA-NNNNNN acompanhar as datas.
        for spec in specs:
            plan = simulate(spec, self.rng, self.now)
            ticket = Ticket.objects.create(
                title=spec.title, description=spec.description, status=plan.status, urgency_perceived=spec.urgency,
                priority=plan.priority, requester=spec.requester, technician=plan.technician, sector=spec.requester.sector,
                category=self.categories[spec.scenario.category], equipment_type=self.equipment.get(spec.scenario.equipment),
                solution=plan.solution, rating=plan.rating, resolved_at=plan.resolved_at,
            )
            comments = [item for item in plan.comments if item[0] <= self.now]
            ticket.created_at = spec.created_at
            ticket.updated_at = max([spec.created_at, *(item[0] for item in plan.history), *(item[0] for item in comments)])
            tickets.append(ticket)
            history_rows += [(TicketHistory(ticket=ticket, previous_status=previous, new_status=new, changed_by=actor, details=details), when)
                             for when, previous, new, actor, details in plan.history]
            comment_rows += [(Comment(ticket=ticket, author=author, text=text), when) for when, author, text in comments]
            if spec.duplicate_role:
                linked[spec.duplicate_role] = ticket
        history_rows += self.confirm_duplicate(linked["principal"], linked["duplicado"])
        # O auto_now (updated_at) e o auto_now_add (created_at) gravam a hora atual; aqui voltam para as datas simuladas.
        Ticket.objects.bulk_update(tickets, ["created_at", "updated_at"], batch_size=200)
        self.bulk_create_dated(TicketHistory, history_rows)
        self.bulk_create_dated(Comment, comment_rows)
        return tickets, len(comment_rows), len(history_rows)

    def daily_specs(self):
        """Sorteia os chamados dia a dia: mais nos dias úteis e um pouco mais nos últimos 30 dias."""
        today = timezone.localdate(self.now)
        for offset in range(DAYS_BACK, -1, -1):
            day = today - timedelta(days=offset)
            trials, chance = (2, 0.12) if day.weekday() >= 5 else (4, 0.36)
            if offset <= 30:
                chance *= 1.25
            count = sum(self.rng.random() < chance for _ in range(trials))
            if offset == 0:
                count = max(count, 3)
            for _ in range(count):
                created = self.business_time(day)
                if created is None:
                    continue
                spec = self.random_spec(created)
                # Parte dos chamados de 1 a 5 dias atrás fica aguardando a resposta do usuário.
                if 1 <= offset <= 5 and not spec.cancel and self.rng.random() < 0.45:
                    spec.forced_status = "AGUARDANDO_USUARIO"
                yield spec

    def similar_specs(self):
        """Chamados recentes com textos parecidos, ainda em aberto ou em atendimento."""
        for group_index, (scenario, tickets) in enumerate(SIMILAR_GROUPS):
            for ticket_index, (title, description, requester, hours_ago, status) in enumerate(tickets):
                role = ("principal", "duplicado")[ticket_index] if group_index == 0 and ticket_index < 2 else ""
                yield TicketSpec(
                    created_at=self.now - timedelta(hours=hours_ago), scenario=scenario, title=title, description=description,
                    requester=self.by_email[requester], technician=self.pick_technician(), triage_technician=self.pick_technician(),
                    priority=scenario.priority, urgency=self.perceived_urgency(scenario.priority), forced_status=status, duplicate_role=role,
                )

    def random_spec(self, created):
        """Sorteia problema, solicitante, técnico e prioridade de um chamado comum."""
        scenario = self.rng.choices(SCENARIOS, weights=[item.weight for item in SCENARIOS])[0]
        priority = self.vary_priority(scenario.priority)
        return TicketSpec(
            created_at=created, scenario=scenario, title=scenario.title, description=scenario.description,
            requester=self.rng.choices(self.requesters, weights=self.requester_weights)[0],
            technician=self.pick_technician(), triage_technician=self.pick_technician(),
            priority=priority, urgency=self.perceived_urgency(priority), cancel=self.rng.random() < 0.05,
        )

    def business_time(self, day):
        """Horário aleatório no expediente (7h30 às 17h30); no dia de hoje, sempre antes de agora."""
        start = timezone.make_aware(datetime.combine(day, time(7, 30)))
        end = min(timezone.make_aware(datetime.combine(day, time(17, 30))), self.now - timedelta(minutes=5))
        if end <= start:
            # Hoje, antes do expediente: usa a madrugada até agora.
            start = timezone.make_aware(datetime.combine(day, time(0, 0)))
            if end <= start:
                return None
        return start + (end - start) * self.rng.random()

    def pick_technician(self):
        """Técnico sorteado pelo peso de cada um."""
        return self.rng.choices(self.technicians, weights=self.technician_weights)[0]

    def vary_priority(self, priority):
        """Na maioria das vezes mantém a prioridade típica do problema; às vezes sobe ou desce um nível."""
        index = LEVELS.index(priority)
        if self.rng.random() < 0.3:
            index += self.rng.choice((-1, 1))
        return LEVELS[min(max(index, 0), len(LEVELS) - 1)]

    def perceived_urgency(self, priority):
        """Urgência informada pelo solicitante: igual à prioridade final ou, com frequência, um nível acima."""
        roll = self.rng.random()
        shift = 0 if roll < 0.5 else 1 if roll < 0.85 else -1
        return LEVELS[min(max(LEVELS.index(priority) + shift, 0), len(LEVELS) - 1)]

    def confirm_duplicate(self, main, duplicate):
        """Confirma o primeiro par do grupo da impressora como duplicado, como a rota confirm-duplicate faria."""
        when = max(self.now - timedelta(hours=2), duplicate.created_at + timedelta(minutes=30))
        link = DuplicateLink.objects.create(ticket=main, duplicate=duplicate, confirmed_by=main.technician)
        DuplicateLink.objects.filter(pk=link.pk).update(created_at=when)
        details = {"duplicidade": {"chamado_principal": main.number, "chamado_duplicado": duplicate.number}}
        rows = []
        for ticket in (main, duplicate):
            rows.append((TicketHistory(ticket=ticket, previous_status=ticket.status, new_status=ticket.status, changed_by=main.technician, details=details), when))
            ticket.updated_at = max(ticket.updated_at, when)
        return rows

    @staticmethod
    def bulk_create_dated(model, rows):
        """Grava em lote e depois corrige created_at, que o auto_now_add preenche com a hora atual."""
        objects = model.objects.bulk_create([obj for obj, _ in rows], batch_size=500)
        for obj, (_, when) in zip(objects, rows):
            obj.created_at = when
        model.objects.bulk_update(objects, ["created_at"], batch_size=500)


def demo_ticket_ids():
    """IDs dos chamados de exemplo: os que têm a marca no primeiro registro do histórico."""
    marked = TicketHistory.objects.filter(previous_status="", details__has_key=DEMO_MARK).order_by()
    return list(marked.values_list("ticket_id", flat=True).distinct())


def remove_demo_tickets():
    """Apaga os chamados de exemplo e tudo o que depende deles; devolve quantos eram.

    O histórico é imutável na aplicação, mas aqui é apagado em lote, só para os chamados de exemplo.
    """
    ids = demo_ticket_ids()
    if not ids:
        return 0
    DuplicateLink.objects.filter(Q(ticket_id__in=ids) | Q(duplicate_id__in=ids)).delete()
    # Arquivos de anexos enviados depois para esses chamados saem do disco só se a transação der certo.
    files = list(Attachment.objects.filter(ticket_id__in=ids).values_list("file", flat=True))
    if files:
        storage = Attachment._meta.get_field("file").storage
        transaction.on_commit(lambda: [storage.delete(name) for name in files])
    TicketHistory.objects.filter(ticket_id__in=ids).delete()
    # Comentários e anexos vão junto (CASCADE).
    Ticket.objects.filter(pk__in=ids).delete()
    return len(ids)


def remove_demo_requesters():
    """Apaga os solicitantes de exemplo que não ficaram ligados a nenhum outro registro."""
    removed = 0
    for user in User.objects.filter(email__endswith=DEMO_EMAIL_DOMAIN):
        try:
            with transaction.atomic():
                user.delete()
            removed += 1
        except ProtectedError:
            pass
    return removed


def ensure_demo_requesters(sectors):
    """Cria (ou reaproveita) os solicitantes de exemplo, sem senha utilizável."""
    requesters = []
    for name, local_part, sector_name, weight in DEMO_REQUESTERS:
        email = f"{local_part}{DEMO_EMAIL_DOMAIN}"
        user = User.objects.filter(email=email).first()
        if user is None:
            # Sem senha (None): a conta existe só como solicitante e não consegue entrar no sistema.
            user = User.objects.create_user(email, None, name=name, role=User.Role.COLLABORATOR, sector=sectors[sector_name])
        requesters.append((user, weight))
    return requesters


class Command(BaseCommand):
    """Gera, recria ou remove os chamados de exemplo."""

    help = "Gera chamados de exemplo dos últimos 120 dias para o dashboard e as telas de chamados."

    def add_arguments(self, parser):
        """Opções --recriar e --remover (não podem ser usadas juntas)."""
        options = parser.add_mutually_exclusive_group()
        options.add_argument("--recriar", action="store_true", help="Apaga os chamados de exemplo e gera de novo, com datas atualizadas.")
        options.add_argument("--remover", action="store_true", help="Apaga os chamados e os solicitantes de exemplo, sem gerar novos.")

    @transaction.atomic
    def handle(self, *args, **options):
        """Executa tudo em uma única transação: se algo falhar, nada muda."""
        existing = len(demo_ticket_ids())
        if options["remover"]:
            removed = remove_demo_tickets()
            users = remove_demo_requesters()
            self.stdout.write(self.style.SUCCESS(f"Removidos {removed} chamado(s) e {users} solicitante(s) de exemplo."))
            return
        if existing and not options["recriar"]:
            self.stdout.write(f"Já existem {existing} chamados de exemplo. Use --recriar para gerar de novo com datas atuais ou --remover para apagá-los.")
            return
        if existing:
            self.stdout.write(f"Removidos {remove_demo_tickets()} chamado(s) de exemplo antigos.")

        # Catálogos e equipe criados pelo seed_initial_data.
        categories = {item.name: item for item in Category.objects.all()}
        equipment = {item.name: item for item in EquipmentType.objects.all()}
        sectors = {item.name: item for item in Sector.objects.all()}
        technicians = list(User.objects.filter(role=User.Role.TECHNICIAN, is_active=True).order_by("name"))
        needed_categories = {item.category for item in SCENARIOS} | {scenario.category for scenario, _ in SIMILAR_GROUPS}
        needed_sectors = {sector for _, _, sector, _ in DEMO_REQUESTERS}
        if not technicians or needed_categories - categories.keys() or needed_sectors - sectors.keys():
            raise CommandError("Faltam técnicos ativos, categorias ou setores. Rode antes: python manage.py seed_initial_data")

        requesters = ensure_demo_requesters(sectors)
        collaborator_email = os.environ.get("INITIAL_COLLABORATOR_EMAIL", "colaborador@chamar.local").strip().lower()
        collaborator = User.objects.filter(email=collaborator_email, is_active=True, sector__isnull=False).first()
        if collaborator:
            requesters.append((collaborator, COLLABORATOR_WEIGHT))

        builder = DemoTicketBuilder(requesters, technicians, categories, equipment)
        tickets, comment_count, history_count = builder.build()

        # Resumo no console.
        now = builder.now
        statuses = Counter(ticket.status for ticket in tickets)
        last_30_days = sum(ticket.created_at >= now - timedelta(days=30) for ticket in tickets)
        today = sum(timezone.localdate(ticket.created_at) == timezone.localdate(now) for ticket in tickets)
        self.stdout.write(self.style.SUCCESS(
            f"{len(tickets)} chamados de exemplo criados nos últimos {DAYS_BACK} dias ({last_30_days} nos últimos 30 dias, {today} hoje)."
        ))
        self.stdout.write("Por status: " + ", ".join(f"{label} {statuses[value]}" for value, label in Ticket.Status.choices if statuses[value]))
        self.stdout.write(f"{comment_count} comentários, {history_count} registros de histórico e 1 duplicidade confirmada.")
