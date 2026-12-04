/**
 * Páginas de chamados: lista com filtros e exportação, abertura de novo chamado
 * e detalhe do chamado (conversa, anexos, histórico, informações e ações).
 */
import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  api, downloadFile, fetchActiveCatalog, fetchAllPages, fetchList, findAttachmentProblem, uploadAttachments, useAction, useResource,
} from '../api'
import { useAuth } from '../auth'
import {
  PRIORITIES, TICKET_STATUS, catalogOptions, describeHistoryEntry, formatDateTime, initials, isTechnician, optionsFrom, priorityLabel, statusLabel,
} from '../format'
import {
  ActionFeedback, Alert, DataTable, DateField, DialogForm, EmptyState, Modal, PageHeader, PageSkeleton, Pagination, Panel, PriorityBadge,
  SelectField, StatusBadge, TextField,
} from '../components/common'
import { IconDownload, IconPaperclip, IconPlus, IconSearch } from '../components/icons'
import { NavbarAction } from '../components/Layout'

// Configurações da lista de chamados:
// - TICKETS_PER_PAGE: chamados exibidos por página.
// - SEARCH_DEBOUNCE_MS: pausa na digitação antes de aplicar a busca.
// - TICKET_FILTERS: nomes dos filtros guardados na URL (os mesmos aceitos pela API).
//   "excluidos=1" abre a lixeira (só técnicos e administradores; a API ignora para os demais).
// - PRIORITY_OPTIONS: opções de prioridade para os campos de seleção.
const TICKETS_PER_PAGE = 10
const SEARCH_DEBOUNCE_MS = 300
const TICKET_FILTERS = ['search', 'status', 'priority', 'category', 'sector', 'technician', 'data_inicio', 'data_fim', 'excluidos']
const PRIORITY_OPTIONS = optionsFrom(PRIORITIES)

/** Coloca o botão "Novo chamado" na navbar (ver NavbarAction em Layout.jsx). */
function NewTicketNavbarAction() {
  return (
    <NavbarAction>
      <Link className="btn primary" to="/chamados/novo"><IconPlus width={16} height={16} /> Novo chamado</Link>
    </NavbarAction>
  )
}

/* ================= Lista ================= */

/**
 * Hook que guarda os filtros e a página atual na URL (query string).
 * Assim, a lista filtrada pode ser recarregada, compartilhada ou acessada pelo botão Voltar.
 * Mudar um filtro volta para a primeira página.
 * @returns {{ filters: object, page: number, activeFilters: object, setFilter: Function, setPage: Function, clearFilters: Function }}
 */
function useTicketFilters() {
  const [searchParams, setSearchParams] = useSearchParams()
  const filters = Object.fromEntries(TICKET_FILTERS.map((name) => [name, searchParams.get(name) ?? '']))
  const page = Number(searchParams.get('page') || 1)

  /**
   * Aplica alterações nos parâmetros da URL: valores preenchidos são gravados e
   * valores vazios são removidos. `replace` evita encher o histórico do navegador.
   */
  const updateParams = (changes) => {
    const nextParams = new URLSearchParams(searchParams)
    Object.entries(changes).forEach(([name, value]) => (value ? nextParams.set(name, value) : nextParams.delete(name)))
    setSearchParams(nextParams, { replace: true })
  }

  return {
    filters,
    page,
    // Apenas os filtros preenchidos, que são enviados à API.
    activeFilters: Object.fromEntries(Object.entries(filters).filter(([, value]) => value)),
    setFilter: (name, value) => updateParams({ [name]: value, page: '' }),
    setPage: (nextPage) => updateParams({ page: nextPage > 1 ? String(nextPage) : '' }),
    clearFilters: () => setSearchParams({}, { replace: true }),
  }
}

/**
 * Mantém o texto digitado localmente e só aplica o filtro após uma pausa na digitação.
 * Essa técnica (debounce) evita uma requisição à API a cada tecla.
 * @param {{ value: string, onSearch: (text: string) => void }} props
 */
function SearchInput({ value, onSearch }) {
  const [text, setText] = useState(value)
  const pendingSearch = useRef(null)
  // Ao sair da tela (ou ser recriado por "Limpar filtros"), descarta a busca ainda agendada,
  // para que ela não reaplique um texto que já foi limpo.
  useEffect(() => {
    const pending = pendingSearch
    return () => clearTimeout(pending.current)
  }, [])
  // A cada tecla, cancela a busca agendada e agenda uma nova.
  const handleChange = (event) => {
    const nextText = event.target.value
    setText(nextText)
    clearTimeout(pendingSearch.current)
    pendingSearch.current = setTimeout(() => onSearch(nextText), SEARCH_DEBOUNCE_MS)
  }
  return (
    <div className="input-icon has-icon search-field">
      <IconSearch width={16} height={16} />
      <input aria-label="Buscar chamados" placeholder="Buscar por número, título ou descrição…" value={text} onChange={handleChange} />
    </div>
  )
}

/**
 * Gera e baixa um arquivo CSV com os chamados informados.
 * - Cada coluna é um par [cabeçalho, função que extrai o valor].
 * - Setor, solicitante e técnico só entram para a equipe técnica.
 * - Cada célula fica entre aspas (aspas internas são duplicadas), e o separador é ";",
 *   padrão do Excel em português.
 * - O caractere \uFEFF (BOM) no início faz o Excel reconhecer a acentuação (UTF-8).
 * @param {object[]} tickets Chamados a exportar.
 * @param {boolean} includeTeamColumns Se deve incluir as colunas da equipe técnica.
 */
function exportTicketsAsCsv(tickets, includeTeamColumns) {
  const columns = [
    ['Chamado', (ticket) => ticket.number],
    ['Título', (ticket) => ticket.title],
    ['Categoria', (ticket) => ticket.category_name],
    ...(includeTeamColumns ? [['Setor', (ticket) => ticket.sector_name], ['Solicitante', (ticket) => ticket.requester_name]] : []),
    ['Prioridade', (ticket) => priorityLabel(ticket.priority)],
    ['Status', (ticket) => statusLabel(ticket.status)],
    ...(includeTeamColumns ? [['Técnico', (ticket) => ticket.technician_name]] : []),
    ['Criado em', (ticket) => formatDateTime(ticket.created_at)],
    ['Atualizado em', (ticket) => formatDateTime(ticket.updated_at)],
  ]
  const csvCell = (value) => `"${String(value ?? '').replaceAll('"', '""')}"`
  const lines = [columns.map(([header]) => header), ...tickets.map((ticket) => columns.map(([, valueOf]) => valueOf(ticket)))]
  const csv = '\uFEFF' + lines.map((cells) => cells.map(csvCell).join(';')).join('\r\n')
  downloadFile(csv, `chamados_${new Date().toISOString().slice(0, 10)}.csv`, 'text/csv;charset=utf-8')
}

/**
 * Página da lista de chamados. O colaborador vê só os próprios chamados ("Meus chamados");
 * técnicos e administradores veem a fila completa, com filtros e colunas extras.
 * A API é quem limita quais chamados cada perfil recebe.
 */
export function TicketListPage() {
  const { user } = useAuth()
  const showTeamColumns = isTechnician(user)
  const { filters, page, activeFilters, setFilter, setPage, clearFilters } = useTicketFilters()
  // A busca e as datas guardam o texto digitado dentro do próprio campo. Esta versão
  // muda a cada "Limpar filtros" e, usada como chave, recria esses campos vazios.
  const [filterInputsVersion, setFilterInputsVersion] = useState(0)
  const exportAction = useAction()
  // Lixeira: lista os chamados excluídos logicamente, com o botão "Restaurar".
  const inTrash = showTeamColumns && filters.excluidos === '1'
  // Começa com a mensagem enviada pela página anterior (ex.: "Chamado movido para a Lixeira").
  const restoreAction = useAction(useLocation().state?.notice)
  // Os filtros viram texto para servir de dependência do useResource:
  // um objeto novo a cada renderização dispararia recargas sem necessidade.
  const filterKey = JSON.stringify(activeFilters)

  // Página atual de chamados, recarregada quando filtros ou página mudam.
  const ticketPage = useResource(
    () => api.get('/tickets/', { params: { ...activeFilters, page, page_size: TICKETS_PER_PAGE } }).then(({ data }) => data),
    [filterKey, page],
  )
  // Opções dos filtros. Setores e técnicos só são buscados para a equipe técnica.
  const filterOptions = useResource(async () => {
    const [categories, sectors, technicians] = await Promise.all([
      fetchList('/categories/'),
      showTeamColumns ? fetchList('/sectors/') : [],
      showTeamColumns ? api.get('/technicians/').then(({ data }) => data) : [],
    ])
    return { categories, sectors, technicians }
  }, [showTeamColumns])

  // Valores derivados para a tela (com padrões seguros enquanto os dados não chegam).
  const options = filterOptions.data ?? { categories: [], sectors: [], technicians: [] }
  const tickets = ticketPage.data?.results ?? []
  const totalTickets = ticketPage.data?.count ?? 0
  const totalPages = Math.max(1, Math.ceil(totalTickets / TICKETS_PER_PAGE))
  /** Cria um campo de seleção ligado a um filtro da URL, com a opção "Todos". */
  const filterSelect = (name, label, selectOptions) => (
    <SelectField label={label} options={selectOptions} placeholder="Todos" value={filters[name]} onChange={(event) => setFilter(name, event.target.value)} />
  )
  /**
   * O DateField avisa a cada tecla: 'AAAA-MM-DD' com a data completa e válida, ou '' enquanto
   * incompleta. Só atualiza a URL quando o valor muda, para não refazer a busca nem voltar à
   * primeira página a cada dígito.
   */
  const setDateFilter = (name, isoDate) => {
    if (isoDate !== filters[name]) setFilter(name, isoDate)
  }
  /** Limpa os filtros da URL e recria os campos de texto (busca e datas) vazios. */
  const clearAllFilters = () => {
    clearFilters()
    setFilterInputsVersion((version) => version + 1)
  }
  /** Restaura um chamado da lixeira; ele volta para a fila com o status que tinha. */
  const restoreTicket = async (ticket) => {
    if (await restoreAction.run(() => api.post(`/tickets/${ticket.id}/restore/`), `Chamado ${ticket.number} restaurado.`)) ticketPage.reload()
  }
  /** Alterna entre a fila normal e a lixeira (os demais filtros continuam valendo). */
  const toggleTrash = () => setFilter('excluidos', inTrash ? '' : '1')
  /** Exporta todos os chamados que atendem aos filtros atuais (todas as páginas, não só a visível). */
  const exportTickets = () => exportAction.run(async () => exportTicketsAsCsv(await fetchAllPages('/tickets/', activeFilters), showTeamColumns))

  // Colunas da tabela. A coluna "Setor / solicitante" só aparece para a equipe técnica.
  const columns = [
    { header: 'Chamado', render: (ticket) => <Link className="ticket-link" to={`/chamados/${ticket.id}`}><strong>{ticket.number}</strong><span>{ticket.title}</span></Link> },
    { header: 'Categoria', render: (ticket) => ticket.category_name },
    ...(showTeamColumns ? [{ header: 'Setor / solicitante', render: (ticket) => <><strong>{ticket.sector_name}</strong><small>{ticket.requester_name}</small></> }] : []),
    { header: 'Prioridade', render: (ticket) => <PriorityBadge priority={ticket.priority} /> },
    { header: 'Status', render: (ticket) => <StatusBadge status={ticket.status} /> },
    { header: 'Atualização', render: (ticket) => formatDateTime(ticket.updated_at) },
  ]
  // Na lixeira o detalhe não abre (o chamado está excluído): mostra a data da exclusão e o botão de restaurar.
  const trashColumns = [
    { header: 'Chamado', render: (ticket) => <span className="ticket-link"><strong>{ticket.number}</strong><span>{ticket.title}</span></span> },
    { header: 'Setor / solicitante', render: (ticket) => <><strong>{ticket.sector_name}</strong><small>{ticket.requester_name}</small></> },
    { header: 'Status', render: (ticket) => <StatusBadge status={ticket.status} /> },
    { header: 'Excluído em', render: (ticket) => formatDateTime(ticket.deleted_at) },
    { header: 'Ações', render: (ticket) => <button type="button" className="btn small" disabled={restoreAction.busy} onClick={() => restoreTicket(ticket)}>Restaurar</button> },
  ]

  return (
    <>
      <NewTicketNavbarAction />
      {/* Cabeçalho: título conforme o perfil e botão de exportação CSV. */}
      <PageHeader
        title={inTrash ? 'Lixeira' : showTeamColumns ? 'Fila de chamados' : 'Meus chamados'}
        description={inTrash ? 'Chamados excluídos logicamente. Eles continuam no banco e podem ser restaurados.'
          : showTeamColumns ? 'Todas as solicitações de suporte dos setores.' : 'Acompanhe suas solicitações e converse com a equipe de TI.'}
        actions={(
          <>
            {showTeamColumns && <button type="button" className="btn" onClick={toggleTrash}>{inTrash ? '← Voltar à fila' : 'Lixeira'}</button>}
            <button type="button" className="btn" onClick={exportTickets} disabled={exportAction.busy}><IconDownload width={16} height={16} /> {exportAction.busy ? 'Exportando…' : 'Exportar CSV'}</button>
          </>
        )}
      />
      <ActionFeedback action={restoreAction} />
      {/* Barra de filtros: busca por texto, seleções e intervalo de datas. */}
      <Panel className="filter-bar">
        <SearchInput key={`busca-${filterInputsVersion}`} value={filters.search} onSearch={(text) => setFilter('search', text)} />
        <div className="filter-grid">
          {filterSelect('status', 'Status', optionsFrom(TICKET_STATUS))}
          {filterSelect('priority', 'Prioridade', PRIORITY_OPTIONS)}
          {filterSelect('category', 'Categoria', catalogOptions(options.categories))}
          {showTeamColumns && filterSelect('sector', 'Setor', catalogOptions(options.sectors))}
          {showTeamColumns && filterSelect('technician', 'Técnico', catalogOptions(options.technicians))}
          <DateField key={`de-${filterInputsVersion}`} label="De" value={filters.data_inicio} onChange={(isoDate) => setDateFilter('data_inicio', isoDate)} />
          <DateField key={`ate-${filterInputsVersion}`} label="Até" value={filters.data_fim} onChange={(isoDate) => setDateFilter('data_fim', isoDate)} />
        </div>
        <button type="button" className="btn small" onClick={clearAllFilters}>Limpar filtros</button>
      </Panel>
      <Alert>{ticketPage.error || exportAction.error}</Alert>
      {/* Resultado: esqueleto na primeira carga, mensagem se não houver chamados, ou tabela com paginação. */}
      {ticketPage.loading && !ticketPage.data ? <PageSkeleton /> : tickets.length === 0
        ? <EmptyState title={inTrash ? 'Lixeira vazia' : 'Nenhum chamado encontrado'} description={inTrash ? 'Nenhum chamado excluído.' : 'Ajuste os filtros ou registre uma nova solicitação.'} />
        : (
          <Panel className="table-panel">
            <DataTable columns={inTrash ? trashColumns : columns} rows={tickets} />
            <Pagination page={page} totalPages={totalPages} totalItems={totalTickets} onChange={setPage} />
          </Panel>
        )}
    </>
  )
}

/* ================= Abertura ================= */

/** Valores iniciais do formulário de novo chamado (urgência média por padrão). */
const EMPTY_TICKET_FORM = { title: '', description: '', category: '', urgency_perceived: 'MEDIA', equipment_type: '' }

/**
 * Página de abertura de chamado. Cria o chamado, envia os anexos escolhidos e
 * leva o usuário ao detalhe do chamado criado, com mensagem de sucesso.
 */
export function NewTicketPage() {
  const navigate = useNavigate()
  const [form, setForm] = useState(EMPTY_TICKET_FORM)
  const [files, setFiles] = useState([])
  const submission = useAction()
  // Categorias e tipos de equipamento ativos, para preencher os campos de seleção.
  const catalogs = useResource(async () => {
    const [categories, equipmentTypes] = await Promise.all([fetchActiveCatalog('/categories/'), fetchActiveCatalog('/equipment-types/')])
    return { categories, equipmentTypes }
  }, [])

  /** Atualiza o campo do formulário identificado pelo atributo `name` do elemento. */
  const updateField = (event) => setForm({ ...form, [event.target.name]: event.target.value })
  /** Valida os arquivos escolhidos; se algum for inválido, mostra o erro e descarta a seleção. */
  const chooseFiles = (event) => {
    const selectedFiles = [...event.target.files]
    const problem = findAttachmentProblem(selectedFiles)
    submission.setError(problem)
    setFiles(problem ? [] : selectedFiles)
  }

  /**
   * Envia o chamado: remove espaços extras dos textos, converte os IDs para número
   * (equipamento é opcional) e, depois de criado, envia os anexos.
   */
  const createTicket = async (event) => {
    event.preventDefault()
    let createdTicket
    const created = await submission.run(async () => {
      const { data } = await api.post('/tickets/', {
        title: form.title.trim(),
        description: form.description.trim(),
        category: Number(form.category),
        urgency_perceived: form.urgency_perceived,
        equipment_type: form.equipment_type ? Number(form.equipment_type) : null,
      })
      createdTicket = data
      await uploadAttachments(data.id, files)
    })
    // A mensagem de sucesso segue no estado da navegação e é exibida na página de detalhe.
    if (created) navigate(`/chamados/${createdTicket.id}`, { state: { notice: `Chamado ${createdTicket.number} criado com sucesso.` } })
  }

  return (
    <>
      <PageHeader title="Novo chamado" description="Descreva o problema com clareza para agilizar o atendimento." />
      <Panel className="narrow-panel">
        <Alert>{catalogs.error || submission.error}</Alert>
        {/* Formulário em grade de duas colunas; "span-2" ocupa a linha inteira. */}
        <form className="form-grid" onSubmit={createTicket}>
          <TextField label="Título" name="title" className="span-2" maxLength={180} value={form.title} onChange={updateField}
            placeholder="Ex.: Impressora do financeiro não liga" required autoFocus />
          <SelectField label="Categoria" name="category" options={catalogOptions(catalogs.data?.categories)} placeholder="Selecione"
            value={form.category} onChange={updateField} required />
          <SelectField label="Urgência percebida" name="urgency_perceived" options={PRIORITY_OPTIONS} value={form.urgency_perceived} onChange={updateField} />
          <SelectField label="Tipo de equipamento" name="equipment_type" options={catalogOptions(catalogs.data?.equipmentTypes)}
            placeholder="Não se aplica" value={form.equipment_type} onChange={updateField} />
          {/* Anexos: o atributo accept filtra os tipos no seletor; a validação real é feita em chooseFiles. */}
          <label className="field">
            <span>Anexos (PNG, JPG ou PDF até 5 MB)</span>
            <input type="file" multiple accept=".png,.jpg,.jpeg,.pdf" onChange={chooseFiles} />
          </label>
          <div className="span-2">
            <TextField label="Descrição" name="description" multiline rows={6} minLength={10} value={form.description} onChange={updateField}
              placeholder="O que aconteceu, quando começou e o que você já tentou." required />
            <p className="field-hint">Não informe senhas, CPF ou outros dados pessoais sensíveis.</p>
          </div>
          <div className="form-actions span-2">
            <button type="button" className="btn" onClick={() => navigate(-1)}>Cancelar</button>
            <button type="submit" className="btn primary" disabled={submission.busy}>{submission.busy ? 'Criando…' : 'Criar chamado'}</button>
          </div>
        </form>
      </Panel>
    </>
  )
}

/* ================= Detalhe ================= */

/**
 * Carrega em paralelo tudo o que a página de detalhe precisa: o chamado, os
 * comentários, os anexos, o histórico e, para a equipe técnica, as categorias
 * ativas (usadas para reclassificar o chamado).
 * @param {string} ticketId Identificador do chamado.
 * @param {boolean} canEditClassification Se o usuário pode alterar categoria e prioridade.
 * @returns {Promise<{ ticket: object, comments: object[], attachments: object[], history: object[], categories: object[] }>}
 */
function loadTicketDetails(ticketId, canEditClassification) {
  const ticketPath = `/tickets/${ticketId}`
  return Promise.all([
    api.get(`${ticketPath}/`),
    api.get(`${ticketPath}/comments/`),
    api.get(`${ticketPath}/attachments/`),
    api.get(`${ticketPath}/history/`),
    canEditClassification ? fetchActiveCatalog('/categories/') : [],
  ]).then(([ticket, comments, attachments, history, categories]) => ({
    ticket: ticket.data, comments: comments.data, attachments: attachments.data, history: history.data, categories,
  }))
}

/**
 * Ações disponíveis conforme o status do chamado e o perfil do usuário.
 * Cada ação tem um rótulo e um estilo, e pode fazer uma requisição direta
 * (`request`) ou abrir um diálogo (`dialog`: 'resolve' ou 'rate').
 *
 * Regras (o fluxo de status é validado também pela API):
 * - Técnico: assume chamados ainda não encerrados que não sejam dele; alterna entre
 *   "em atendimento" e "aguardando usuário"; resolve; e fecha chamados resolvidos.
 * - Qualquer perfil: cancela chamados ainda abertos.
 * - Solicitante: reabre chamados resolvidos e avalia o atendimento uma única vez.
 * @param {object} ticket Chamado atual.
 * @param {object} user Usuário logado.
 * @returns {{ label: string, variant?: string, request?: Function, successMessage?: string, dialog?: string }[]}
 */
function availableTicketActions(ticket, user) {
  const technician = isTechnician(user)
  const requester = !technician
  // Cria uma ação que muda o status do chamado.
  const changeStatus = (status, label, successMessage, variant) => ({ label, variant, request: () => api.post(`/tickets/${ticket.id}/status/`, { status }), successMessage })
  const actions = []
  if (technician && ticket.status !== 'FECHADO' && ticket.status !== 'CANCELADO' && ticket.status !== 'RESOLVIDO' && ticket.technician !== user.id) {
    actions.push({ label: 'Assumir chamado', variant: 'primary', request: () => api.post(`/tickets/${ticket.id}/assign/`), successMessage: 'Chamado assumido.' })
  }
  if (technician && ticket.status === 'EM_ATENDIMENTO') actions.push(changeStatus('AGUARDANDO_USUARIO', 'Aguardar usuário', 'Aguardando retorno do usuário.'))
  if (technician && ticket.status === 'AGUARDANDO_USUARIO') actions.push(changeStatus('EM_ATENDIMENTO', 'Retomar atendimento', 'Atendimento retomado.'))
  if (technician && ['EM_ATENDIMENTO', 'AGUARDANDO_USUARIO'].includes(ticket.status)) actions.push({ label: 'Resolver chamado', variant: 'primary', dialog: 'resolve' })
  if (technician && ticket.status === 'RESOLVIDO') actions.push(changeStatus('FECHADO', 'Fechar chamado', 'Chamado fechado.'))
  if (ticket.status === 'ABERTO') actions.push(changeStatus('CANCELADO', 'Cancelar chamado', 'Chamado cancelado.', 'danger'))
  if (requester && ticket.status === 'RESOLVIDO') actions.push(changeStatus('EM_ATENDIMENTO', 'Reabrir chamado', 'Chamado reaberto.'))
  if (requester && ['RESOLVIDO', 'FECHADO'].includes(ticket.status) && !ticket.rating) actions.push({ label: 'Avaliar atendimento', variant: 'primary', dialog: 'rate' })
  return actions
}

/**
 * Conversa do chamado: lista de comentários e formulário para enviar um novo.
 * O campo só é limpo quando o envio dá certo, para não perder o texto em caso de erro.
 * @param {{ comments: object[], onSend: (text: string) => Promise<boolean>, busy: boolean }} props
 */
function CommentThread({ comments, onSend, busy }) {
  const [text, setText] = useState('')
  const sendComment = async (event) => {
    event.preventDefault()
    if (await onSend(text.trim())) setText('')
  }
  return (
    <Panel title="Conversa" aside={<small>{comments.length} comentário(s)</small>}>
      {/* Cada comentário mostra avatar com iniciais, autor, data e texto (quebras de linha preservadas). */}
      {comments.length === 0 ? <p className="muted">Ainda não há comentários.</p> : (
        <ul className="comment-list">
          {comments.map((comment) => (
            <li key={comment.id}>
              <span className="avatar small">{initials(comment.author_name)}</span>
              <div>
                <header><strong>{comment.author_name}</strong><time>{formatDateTime(comment.created_at)}</time></header>
                <p className="preserve-lines">{comment.text}</p>
              </div>
            </li>
          ))}
        </ul>
      )}
      <form className="form-stack" onSubmit={sendComment}>
        <TextField label="Novo comentário" multiline rows={3} value={text} onChange={(event) => setText(event.target.value)} placeholder="Escreva uma atualização ou dúvida…" required />
        <button type="submit" className="btn primary align-end" disabled={busy}>Enviar comentário</button>
      </form>
    </Panel>
  )
}

/**
 * Lista de anexos do chamado, com botão para anexar novos arquivos e para baixar os existentes.
 * @param {{ attachments: object[], onUpload: (files: File[]) => void, onDownload: (attachment: object) => void }} props
 */
function AttachmentList({ attachments, onUpload, onDownload }) {
  // O <input type="file"> fica escondido dentro de um <label> com aparência de botão;
  // clicar no rótulo abre o seletor de arquivos.
  const uploadButton = (
    <label className="btn small">
      <IconPaperclip width={16} height={16} /> Anexar
      <input className="sr-only" type="file" multiple accept=".png,.jpg,.jpeg,.pdf" onChange={(event) => onUpload([...event.target.files])} />
    </label>
  )
  return (
    <Panel title="Anexos" aside={uploadButton}>
      {attachments.length === 0 ? <p className="muted">Nenhum arquivo anexado.</p> : (
        <ul className="attachment-list">
          {attachments.map((attachment) => (
            <li key={attachment.id}>
              <button type="button" className="btn block" onClick={() => onDownload(attachment)}>
                <IconDownload width={16} height={16} />
                <span>{attachment.original_name}</span>
                <small>{formatDateTime(attachment.created_at)}</small>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

/**
 * Linha do tempo com o histórico do chamado: o que mudou, quem mudou e quando.
 * @param {{ entries: object[] }} props Registros de histórico vindos da API.
 */
function HistoryTimeline({ entries }) {
  return (
    <Panel title="Histórico">
      <ol className="timeline">
        {entries.map((entry) => (
          <li key={entry.id}>
            <strong>{describeHistoryEntry(entry)}</strong>
            <small>{entry.changed_by_name} · {formatDateTime(entry.created_at)}</small>
          </li>
        ))}
      </ol>
    </Panel>
  )
}

/**
 * Linha "rótulo: valor" do painel de informações (lista de definições <dl>).
 * @param {{ label: string, children: React.ReactNode }} props
 */
function InfoRow({ label, children }) {
  return <div className="info-row"><dt>{label}</dt><dd>{children}</dd></div>
}

/**
 * Diálogo em que o técnico descreve a solução aplicada antes de resolver o chamado.
 * @param {{ open: boolean, onClose: () => void, onResolve: (solution: string) => void, busy: boolean }} props
 */
function ResolveDialog({ open, onClose, onResolve, busy }) {
  const [solution, setSolution] = useState('')
  return (
    <Modal title="Resolver chamado" open={open} onClose={onClose}>
      <DialogForm onSubmit={() => onResolve(solution.trim())} onCancel={onClose} busy={busy} submitLabel="Confirmar solução">
        <TextField label="Solução aplicada" multiline rows={5} minLength={10} value={solution} onChange={(event) => setSolution(event.target.value)}
          placeholder="Descreva o diagnóstico e a solução." required />
      </DialogForm>
    </Modal>
  )
}

/** Opções de nota da avaliação, de 5 a 1 estrela (ex.: "★★★★★ (5)"). */
const RATING_OPTIONS = [5, 4, 3, 2, 1].map((score) => ({ value: score, label: `${'★'.repeat(score)} (${score})` }))

/**
 * Diálogo em que o solicitante avalia o atendimento (nota de 1 a 5; padrão 5).
 * @param {{ open: boolean, onClose: () => void, onRate: (rating: number) => void, busy: boolean }} props
 */
function RateDialog({ open, onClose, onRate, busy }) {
  const [rating, setRating] = useState(5)
  return (
    <Modal title="Avaliar atendimento" open={open} onClose={onClose}>
      <DialogForm onSubmit={() => onRate(Number(rating))} onCancel={onClose} busy={busy} submitLabel="Enviar avaliação">
        <SelectField label="Como foi o atendimento?" options={RATING_OPTIONS} value={rating} onChange={(event) => setRating(event.target.value)} />
      </DialogForm>
    </Modal>
  )
}

/**
 * Página de detalhe do chamado. Mostra descrição, conversa, anexos e histórico
 * à esquerda, e informações e ações à direita. Técnicos podem alterar a
 * categoria e a prioridade diretamente no painel de informações.
 */
export function TicketDetailPage() {
  const { id: ticketId } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const { user } = useAuth()
  const canEditClassification = isTechnician(user)
  // Começa com a mensagem enviada pela página anterior (ex.: "Chamado criado com sucesso").
  const ticketAction = useAction(location.state?.notice)
  // Diálogo aberto no momento: '' (nenhum), 'resolve' ou 'rate'.
  const [openDialog, setOpenDialog] = useState('')
  const details = useResource(() => loadTicketDetails(ticketId, canEditClassification), [ticketId, canEditClassification])

  // Primeira carga: esqueleto. Falha sem dados (inexistente ou sem acesso): mensagem.
  if (details.loading && !details.data) return <PageSkeleton />
  if (!details.data) return <EmptyState title="Chamado indisponível" description={details.error || 'Ele pode não existir ou você não possui acesso.'} />

  const { ticket, comments, attachments, history, categories } = details.data
  const ticketPath = `/tickets/${ticket.id}`

  /** Executa a ação, fecha o diálogo e recarrega os dados. Retorna true se deu certo. */
  const performAction = async (request, successMessage) => {
    const succeeded = await ticketAction.run(request, successMessage)
    if (succeeded) {
      setOpenDialog('')
      details.reload()
    }
    return succeeded
  }

  // Ações da página:
  // - updateTicketField: altera um campo do chamado (categoria ou prioridade).
  // - sendComment: publica um comentário na conversa.
  // - uploadFiles: valida e envia novos anexos.
  // - downloadAttachment: baixa o anexo pela API autenticada (o arquivo não tem link público).
  const updateTicketField = (field, value) => performAction(() => api.patch(`${ticketPath}/`, { [field]: value }), 'Chamado atualizado.')
  const sendComment = (text) => performAction(() => api.post(`${ticketPath}/comments/`, { text }), 'Comentário enviado.')
  const uploadFiles = (files) => {
    const problem = findAttachmentProblem(files)
    if (problem) return ticketAction.setError(problem)
    return performAction(() => uploadAttachments(ticket.id, files), 'Anexo enviado.')
  }
  const downloadAttachment = (attachment) => ticketAction.run(async () => {
    const { data } = await api.get(`/attachments/${attachment.id}/download/`, { responseType: 'blob' })
    downloadFile(data, attachment.original_name, attachment.mime_type)
  })
  const closeDialog = () => setOpenDialog('')
  /**
   * Exclusão lógica (só técnicos e administradores): o chamado sai das listas e do
   * dashboard, mas continua no banco e pode ser restaurado pela Lixeira.
   */
  const deleteTicket = async () => {
    if (!window.confirm(`Excluir o chamado ${ticket.number}? Ele irá para a Lixeira e poderá ser restaurado.`)) return
    if (await ticketAction.run(() => api.post(`${ticketPath}/delete/`))) {
      navigate('/chamados?excluidos=1', { state: { notice: `Chamado ${ticket.number} movido para a Lixeira.` } })
    }
  }

  return (
    <>
      <NewTicketNavbarAction />
      {/* Cabeçalho: título, número, data de abertura e status atual. */}
      <PageHeader title={ticket.title} description={`${ticket.number} · aberto em ${formatDateTime(ticket.created_at)}`}
        actions={<StatusBadge status={ticket.status} />} />
      <Link className="back-link" to="/chamados">← Voltar aos chamados</Link>
      <ActionFeedback action={ticketAction} />

      <div className="detail-layout">
        {/* Coluna principal: descrição (e solução, se houver), conversa, anexos e histórico. */}
        <div className="detail-column">
          <Panel title="Descrição">
            <p className="preserve-lines">{ticket.description}</p>
            {ticket.solution && <div className="solution-box"><strong>Solução aplicada</strong><p className="preserve-lines">{ticket.solution}</p></div>}
          </Panel>
          <CommentThread comments={comments} onSend={sendComment} busy={ticketAction.busy} />
          <AttachmentList attachments={attachments} onUpload={uploadFiles} onDownload={downloadAttachment} />
          <HistoryTimeline entries={history} />
        </div>

        {/* Coluna lateral: dados do chamado e botões de ação. */}
        <aside className="detail-column">
          <Panel title="Informações">
            <dl className="info-list">
              <InfoRow label="Solicitante">{ticket.requester_name}</InfoRow>
              <InfoRow label="Setor">{ticket.sector_name}</InfoRow>
              {/* Categoria e prioridade: editáveis para a equipe técnica, apenas leitura para o solicitante. */}
              <InfoRow label="Categoria">
                {canEditClassification
                  ? <select aria-label="Alterar categoria" value={ticket.category} onChange={(event) => updateTicketField('category', Number(event.target.value))}>
                      {catalogOptions(categories).map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
                    </select>
                  : ticket.category_name}
              </InfoRow>
              <InfoRow label="Urgência percebida">{priorityLabel(ticket.urgency_perceived)}</InfoRow>
              <InfoRow label="Prioridade">
                {canEditClassification
                  ? <select aria-label="Alterar prioridade" value={ticket.priority} onChange={(event) => updateTicketField('priority', event.target.value)}>
                      {PRIORITY_OPTIONS.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
                    </select>
                  : <PriorityBadge priority={ticket.priority} />}
              </InfoRow>
              <InfoRow label="Equipamento">{ticket.equipment_type_name || '—'}</InfoRow>
              <InfoRow label="Responsável">{ticket.technician_name || 'Não atribuído'}</InfoRow>
              <InfoRow label="Atualizado em">{formatDateTime(ticket.updated_at)}</InfoRow>
            </dl>
          </Panel>
          {/* Botões de ação: abrem um diálogo ou executam a requisição na hora. */}
          <Panel title="Ações" className="action-panel">
            {availableTicketActions(ticket, user).map((action) => (
              <button key={action.label} type="button" className={`btn block ${action.variant ?? ''}`} disabled={ticketAction.busy}
                onClick={() => (action.dialog ? setOpenDialog(action.dialog) : performAction(action.request, action.successMessage))}>
                {action.label}
              </button>
            ))}
            {canEditClassification && (
              <button type="button" className="btn block danger" disabled={ticketAction.busy} onClick={deleteTicket}>Excluir chamado</button>
            )}
          </Panel>
        </aside>
      </div>

      {/* Diálogos de resolução e de avaliação, exibidos conforme `openDialog`. */}
      <ResolveDialog open={openDialog === 'resolve'} onClose={closeDialog} busy={ticketAction.busy}
        onResolve={(solution) => performAction(() => api.post(`${ticketPath}/resolve/`, { solution }), 'Chamado resolvido.')} />
      <RateDialog open={openDialog === 'rate'} onClose={closeDialog} busy={ticketAction.busy}
        onRate={(rating) => performAction(() => api.post(`${ticketPath}/rate/`, { rating }), 'Obrigado pela avaliação!')} />
    </>
  )
}
