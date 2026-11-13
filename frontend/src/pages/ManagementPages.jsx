/**
 * Páginas de gestão: dashboard de indicadores, cadastros (setores, categorias
 * e equipamentos), administração de usuários e perfil do usuário logado.
 */
import { useEffect, useRef, useState } from 'react'
import { api, downloadFile, fetchList, useAction, useResource } from '../api'
import { useAuth } from '../auth'
import {
  PRIVACY_POLICY_VERSION, ROLES, catalogOptions, formatDateTime, formatDuration, formatIsoDate, initials, optionsFrom, roleLabel, toIsoDate,
} from '../format'
import {
  ActionFeedback, Alert, Badge, CheckboxField, DataTable, DateField, DialogForm, EmptyState, Modal, PageHeader, PageSkeleton, Panel,
  PasswordField, SelectField, TextField,
} from '../components/common'
import { IconCalendar, IconDownload, IconPlus, IconRefresh } from '../components/icons'
import { NavbarAction } from '../components/Layout'

/* ================= Dashboard ================= */

/** Períodos rápidos do dashboard. O `value` é o código aceito pela API no parâmetro `periodo`. */
const QUICK_PERIODS = [
  { value: 'hoje', label: 'Hoje' },
  { value: '7d', label: '7 dias' },
  { value: '30d', label: '30 dias' },
  { value: '90d', label: '90 dias' },
  { value: 'tudo', label: 'Tudo' },
]

/**
 * Atalhos do intervalo personalizado; cada um devolve { start, end } em AAAA-MM-DD.
 * Usa a regra do JavaScript em que o dia 0 de um mês é o último dia do mês anterior
 * (assim, `new Date(year, month, 0)` é o fim do mês passado).
 * @param {Date} [today] Data de referência (padrão: hoje).
 */
function customRangeShortcuts(today = new Date()) {
  const year = today.getFullYear()
  const month = today.getMonth()
  const range = (startDate, endDate) => ({ start: toIsoDate(startDate), end: toIsoDate(endDate) })
  return [
    { label: 'Este mês', ...range(new Date(year, month, 1), today) },
    { label: 'Mês passado', ...range(new Date(year, month - 1, 1), new Date(year, month, 0)) },
    { label: 'Últimos 6 meses', ...range(new Date(year, month - 5, 1), today) },
    { label: 'Este ano', ...range(new Date(year, 0, 1), today) },
  ]
}

/** Parâmetros da API: período rápido ({ periodo }) ou intervalo personalizado ({ data_inicio, data_fim }). */
const periodParams = (period) => (period.start ? { data_inicio: period.start, data_fim: period.end } : { periodo: period.quick })

/**
 * Valida o intervalo personalizado. Como as datas estão em AAAA-MM-DD, a
 * comparação de texto já respeita a ordem cronológica.
 * @param {string} start Data inicial.
 * @param {string} end Data final.
 * @returns {string} Mensagem do problema, ou texto vazio se o intervalo for válido.
 */
function rangeProblem(start, end) {
  if (!start || !end) return 'Escolha as duas datas.'
  if (start > end) return 'A data inicial não pode ser posterior à final.'
  return ''
}

/**
 * Janela flutuante para escolher um intervalo de datas, com atalhos prontos
 * e dois campos de data. O botão "Aplicar" só é liberado com um intervalo válido.
 * @param {{ initialRange: { start?: string, end?: string }, onApply: (range: { start: string, end: string }) => void, onCancel: () => void }} props
 */
function CustomRangePopover({ initialRange, onApply, onCancel }) {
  const [start, setStart] = useState(initialRange.start ?? '')
  const [end, setEnd] = useState(initialRange.end ?? toIsoDate(new Date()))
  // Contador usado como chave dos campos de data (ver chooseShortcut).
  const [fieldsVersion, setFieldsVersion] = useState(0)
  const popoverRef = useRef(null)
  const problem = rangeProblem(start, end)

  // Fecha ao clicar fora do seletor de período (o botão "Personalizado" já alterna sozinho) ou apertar Esc.
  useEffect(() => {
    const selector = popoverRef.current?.closest('.period-selector')
    const closeOnOutsideClick = (event) => !selector?.contains(event.target) && onCancel()
    const closeOnEscape = (event) => event.key === 'Escape' && onCancel()
    document.addEventListener('mousedown', closeOnOutsideClick)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('mousedown', closeOnOutsideClick)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [onCancel])

  /**
   * Atalho preenche as duas datas; a nova "versão" recria os campos com os valores do atalho.
   * Isso é necessário porque o DateField guarda o texto digitado internamente e só
   * lê o `value` recebido quando é criado.
   */
  const chooseShortcut = (shortcut) => {
    setStart(shortcut.start)
    setEnd(shortcut.end)
    setFieldsVersion((version) => version + 1)
  }

  return (
    <div ref={popoverRef} className="range-popover" role="dialog" aria-label="Período personalizado">
      {/* Atalhos de intervalo (este mês, mês passado etc.). */}
      <div className="chip-row">
        {customRangeShortcuts().map((shortcut) => (
          <button key={shortcut.label} type="button" className="chip" onClick={() => chooseShortcut(shortcut)}>{shortcut.label}</button>
        ))}
      </div>
      <hr />
      {/* Campos de data inicial e final; a chave muda ao escolher um atalho, recriando-os. */}
      <div className="range-fields" key={fieldsVersion}>
        <DateField label="De" value={start} onChange={setStart} autoFocus />
        <DateField label="Até" value={end} onChange={setEnd} />
      </div>
      {problem && <p className="muted">{problem}</p>}
      <div className="form-actions">
        <button type="button" className="btn" onClick={onCancel}>Cancelar</button>
        <button type="button" className="btn primary" disabled={Boolean(problem)} onClick={() => onApply({ start, end })}>Aplicar</button>
      </div>
    </div>
  )
}

/**
 * Seletor de período do dashboard: botões de período rápido, botão "Personalizado"
 * (que abre o CustomRangePopover e, depois de aplicado, mostra as datas escolhidas)
 * e botão para atualizar os dados.
 * @param {{ period: { quick?: string, start?: string, end?: string }, onChange: Function, onRefresh: Function, refreshing: boolean }} props
 */
function PeriodSelector({ period, onChange, onRefresh, refreshing }) {
  const [customOpen, setCustomOpen] = useState(false)
  const customLabel = period.start ? `${formatIsoDate(period.start)} – ${formatIsoDate(period.end)}` : 'Personalizado'
  /** Aplica o intervalo escolhido e fecha a janela. */
  const applyCustomRange = (range) => {
    onChange(range)
    setCustomOpen(false)
  }

  return (
    <div className="period-selector">
      {/* Grupo de botões alternáveis; aria-pressed indica qual período está ativo. */}
      <div className="period-bar" role="group" aria-label="Período do dashboard">
        {QUICK_PERIODS.map(({ value, label }) => (
          <button key={value} type="button" className={`period-option${period.quick === value ? ' active' : ''}`}
            aria-pressed={period.quick === value} onClick={() => onChange({ quick: value })}>
            {label}
          </button>
        ))}
        <button type="button" className={`period-option${period.start ? ' active' : ''}`} aria-pressed={Boolean(period.start)}
          aria-expanded={customOpen} onClick={() => setCustomOpen((open) => !open)}>
          <IconCalendar width={15} height={15} /> {customLabel}
        </button>
      </div>
      <button type="button" className="btn icon-only" onClick={onRefresh} disabled={refreshing} aria-label="Atualizar dados" title="Atualizar dados">
        <IconRefresh width={16} height={16} />
      </button>
      {customOpen && <CustomRangePopover initialRange={period} onApply={applyCustomRange} onCancel={() => setCustomOpen(false)} />}
    </div>
  )
}

/**
 * Busca em paralelo os cinco relatórios do dashboard para o período escolhido:
 * resumo, por setor, por técnico, por categoria e evolução diária.
 * @param {{ quick?: string, start?: string, end?: string }} period
 */
function loadDashboard(period) {
  const params = periodParams(period)
  const report = (name) => api.get(`/dashboard/${name}/`, { params }).then(({ data }) => data)
  return Promise.all([report('summary'), report('by-sector'), report('by-technician'), report('by-category'), report('timeline')])
    .then(([summary, bySector, byTechnician, byCategory, timeline]) => ({ summary, bySector, byTechnician, byCategory, timeline }))
}

/**
 * Converte o resumo da API nos cartões de indicadores: pares [rótulo, valor já formatado].
 * @param {object} summary Resumo retornado por /dashboard/summary/.
 */
function summaryCards(summary) {
  return [
    ['Total de chamados', summary.total],
    ['Abertos', summary.opened],
    ['Em atendimento', summary.in_progress],
    ['Encerrados', summary.closed],
    ['Tempo médio de resolução', formatDuration(summary.average_resolution_seconds)],
    ['Taxa de resolução', `${summary.resolution_rate}%`],
  ]
}

/**
 * Gráfico de barras horizontais (ranking). A largura de cada barra é proporcional
 * ao maior total da lista, que ocupa 100%. O mínimo de 1 evita divisão por zero.
 * @param {{ title: string, rows: object[], labelKey: string }} props
 *   `labelKey` é o campo do item usado como rótulo (ex.: "sector__name").
 */
function RankingChart({ title, rows, labelKey }) {
  const highestTotal = Math.max(1, ...rows.map((row) => row.total))
  return (
    <Panel title={title}>
      {rows.length === 0 ? <p className="muted">Sem dados no período.</p> : (
        <ul className="bar-chart">
          {rows.map((row) => (
            <li key={row[labelKey]}>
              <span title={row[labelKey]}>{row[labelKey]}</span>
              <div className="bar-track"><span style={{ width: `${(row.total / highestTotal) * 100}%` }} /></div>
              <strong>{row.total}</strong>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

/**
 * Gráfico de linhas em SVG com os chamados abertos e encerrados por dia.
 * Desenhado à mão, sem biblioteca de gráficos, para manter o projeto leve.
 * @param {{ points: { opened: number, resolved: number }[] }} props Um ponto por dia.
 */
function TimelineChart({ points }) {
  // Dimensões da área de desenho (em unidades do viewBox; o SVG se ajusta à largura do painel).
  const width = 600
  const height = 200
  const padding = 20
  const highestValue = Math.max(1, ...points.flatMap((point) => [point.opened, point.resolved]))
  /**
   * Gera as coordenadas "x,y" de uma série para o <polyline>.
   * x: pontos distribuídos igualmente na largura disponível.
   * y: proporcional ao maior valor; como no SVG o eixo Y cresce para baixo, o valor é invertido.
   */
  const polylineFor = (key) => points.map((point, index) => {
    const x = padding + (index * (width - padding * 2)) / Math.max(points.length - 1, 1)
    const y = height - padding - (point[key] / highestValue) * (height - padding * 2)
    return `${x},${y}`
  }).join(' ')

  return (
    <Panel title="Evolução no período">
      {points.length === 0 ? <p className="muted">Sem dados no período.</p> : (
        <>
          {/* Linha de base (eixo X) e as duas séries do gráfico. */}
          <svg className="timeline-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Chamados abertos e encerrados por dia">
            <line x1={padding} y1={height - padding} x2={width - padding} y2={height - padding} />
            <polyline className="series-opened" points={polylineFor('opened')} />
            <polyline className="series-resolved" points={polylineFor('resolved')} />
          </svg>
          <div className="chart-legend"><span className="series-opened">Abertos</span><span className="series-resolved">Encerrados</span></div>
        </>
      )}
    </Panel>
  )
}

/**
 * Página do dashboard (técnicos e administradores). Mostra cartões de indicadores,
 * rankings e a evolução no período escolhido, com exportação em CSV.
 */
export function DashboardPage() {
  // Período atual: { quick } para período rápido ou { start, end } para intervalo personalizado.
  const [period, setPeriod] = useState({ quick: '30d' })
  const csvExport = useAction()
  const dashboard = useResource(() => loadDashboard(period), [period.quick, period.start, period.end])

  /** Baixa o CSV gerado pela API, com o período no nome do arquivo. */
  const exportCsv = () => csvExport.run(async () => {
    const { data } = await api.get('/dashboard/export.csv', { params: periodParams(period), responseType: 'blob' })
    const fileSuffix = period.start ? `${period.start}_a_${period.end}` : period.quick
    downloadFile(data, `dashboard_${fileSuffix}.csv`, 'text/csv')
  })

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Indicadores agregados do atendimento de suporte."
        actions={(
          <>
            <PeriodSelector period={period} onChange={setPeriod} onRefresh={dashboard.reload} refreshing={dashboard.loading} />
            <button type="button" className="btn" onClick={exportCsv} disabled={csvExport.busy}><IconDownload width={16} height={16} /> CSV</button>
          </>
        )}
      />
      <Alert>{dashboard.error || csvExport.error}</Alert>
      {dashboard.loading && !dashboard.data ? <PageSkeleton /> : dashboard.data && (
        <>
          {/* Cartões com os números principais do período. */}
          <section className="metric-grid">
            {summaryCards(dashboard.data.summary).map(([label, value]) => (
              <article key={label} className="metric-card"><span>{label}</span><strong>{value ?? 0}</strong></article>
            ))}
          </section>
          {/* Rankings por setor, técnico e categoria, e gráfico de evolução. */}
          <section className="dashboard-grid">
            <RankingChart title="Setores com mais chamados" rows={dashboard.data.bySector} labelKey="sector__name" />
            <RankingChart title="Chamados encerrados por técnico" rows={dashboard.data.byTechnician} labelKey="technician__name" />
            <RankingChart title="Chamados por categoria" rows={dashboard.data.byCategory} labelKey="category__name" />
            <TimelineChart points={dashboard.data.timeline} />
          </section>
        </>
      )}
    </>
  )
}

/* ================= Cadastros (setores, categorias, equipamentos) ================= */

/**
 * Configuração de cada cadastro simples. Os três têm a mesma estrutura (nome e
 * situação ativo/inativo), então uma única página (CatalogPage) atende a todos.
 */
export const CATALOGS = {
  sectors: { title: 'Setores', singular: 'setor', path: '/sectors/', description: 'Áreas atendidas pela equipe de TI.' },
  categories: { title: 'Categorias', singular: 'categoria', path: '/categories/', description: 'Classificação dos chamados.' },
  equipmentTypes: { title: 'Equipamentos', singular: 'equipamento', path: '/equipment-types/', description: 'Tipos de equipamento disponíveis nos chamados.' },
}

/**
 * Página genérica de cadastro: lista os itens, permite criar, editar e
 * ativar/inativar. Itens não são excluídos, apenas inativados, para preservar
 * os chamados antigos que os referenciam.
 * @param {{ catalog: keyof typeof CATALOGS }} props Qual cadastro exibir.
 */
export function CatalogPage({ catalog }) {
  const { title, singular, path, description } = CATALOGS[catalog]
  const items = useResource(() => fetchList(path), [path])
  const saveAction = useAction()
  // `editingItem`: null com o modal fechado; {} para novo item; o próprio item ao editar.
  const [editingItem, setEditingItem] = useState(null)
  const [itemName, setItemName] = useState('')

  /** Abre o modal para criar (sem argumento) ou editar o item informado. */
  const openEditor = (item = {}) => {
    setEditingItem(item)
    setItemName(item.name ?? '')
  }
  const closeEditor = () => setEditingItem(null)

  /** Salva o item: PATCH se já existe (tem id), POST se é novo. Em caso de sucesso, fecha e recarrega. */
  const saveItem = async () => {
    const payload = { name: itemName.trim() }
    const saveRequest = () => (editingItem.id ? api.patch(`${path}${editingItem.id}/`, payload) : api.post(path, payload))
    if (await saveAction.run(saveRequest, 'Registro salvo com sucesso.')) {
      closeEditor()
      items.reload()
    }
  }
  /** Alterna o item entre ativo e inativo. */
  const toggleActive = async (item) => {
    if (await saveAction.run(() => api.patch(`${path}${item.id}/`, { active: !item.active }), 'Status atualizado.')) items.reload()
  }

  // Colunas da tabela: nome, situação e botões de ação.
  const columns = [
    { header: 'Nome', render: (item) => <strong>{item.name}</strong> },
    { header: 'Status', render: (item) => <Badge tone={item.active ? 'success' : 'neutral'}>{item.active ? 'Ativo' : 'Inativo'}</Badge> },
    {
      header: 'Ações',
      render: (item) => (
        <div className="row-actions">
          <button type="button" className="btn small" onClick={() => openEditor(item)}>Editar</button>
          <button type="button" className="btn small" onClick={() => toggleActive(item)}>{item.active ? 'Inativar' : 'Ativar'}</button>
        </div>
      ),
    },
  ]

  return (
    <>
      {/* Botão "Novo ..." exibido na navbar. */}
      <NavbarAction><button type="button" className="btn primary" onClick={() => openEditor()}><IconPlus width={16} height={16} /> Novo {singular}</button></NavbarAction>
      <PageHeader title={title} description={description} />
      <ActionFeedback action={saveAction} />
      <Alert>{items.error}</Alert>
      {/* Esqueleto na primeira carga, mensagem se a lista estiver vazia, ou tabela. */}
      {items.loading && !items.data ? <PageSkeleton /> : items.data?.length === 0
        ? <EmptyState title={`Nenhum ${singular} cadastrado`} />
        : <Panel className="table-panel"><DataTable columns={columns} rows={items.data ?? []} /></Panel>}
      {/* Modal de criação/edição, aberto quando há um item em edição. */}
      <Modal title={`${editingItem?.id ? 'Editar' : 'Novo'} ${singular}`} open={editingItem !== null} onClose={closeEditor}>
        <DialogForm onSubmit={saveItem} onCancel={closeEditor} busy={saveAction.busy}>
          <TextField label="Nome" value={itemName} onChange={(event) => setItemName(event.target.value)} required autoFocus />
        </DialogForm>
      </Modal>
    </>
  )
}

/* ================= Usuários ================= */

// Opções de perfil para o campo de seleção e valores iniciais do formulário de novo usuário.
const ROLE_OPTIONS = optionsFrom(ROLES)
const NEW_USER_FORM = { name: '', email: '', role: 'COLABORADOR', sector: '', is_active: true, password: '' }

/** Busca em paralelo os usuários (ordenados por nome) e os setores (para o campo de setor). */
function loadUsersAndSectors() {
  return Promise.all([fetchList('/users/', { ordering: 'name' }), fetchList('/sectors/')]).then(([users, sectors]) => ({ users, sectors }))
}

/**
 * Página de administração de usuários (somente administradores): lista, cria,
 * edita e anonimiza usuários.
 */
export function UsersPage() {
  const directory = useResource(loadUsersAndSectors, [])
  const userAction = useAction()
  // `editingUser`: null com o modal fechado; {} para novo usuário; o próprio usuário ao editar.
  const [editingUser, setEditingUser] = useState(null)
  const [form, setForm] = useState(NEW_USER_FORM)

  /**
   * Abre o modal. Ao editar, preenche o formulário com os dados do usuário;
   * o setor vazio vira '' (opção "Sem setor") e a senha não é carregada.
   */
  const openEditor = (user) => {
    setEditingUser(user ?? {})
    setForm(user ? { ...NEW_USER_FORM, ...user, sector: user.sector ?? '', password: '' } : NEW_USER_FORM)
  }
  const closeEditor = () => setEditingUser(null)
  /** Cria o tratador de alteração de um campo; caixas de seleção usam `checked` em vez de `value`. */
  const updateField = (field) => (event) => setForm({ ...form, [field]: event.target.type === 'checkbox' ? event.target.checked : event.target.value })

  /**
   * Salva o usuário. A senha provisória só é enviada na criação; na edição,
   * apenas os dados cadastrais são atualizados.
   */
  const saveUser = async () => {
    const payload = { name: form.name.trim(), email: form.email.trim(), role: form.role, sector: form.sector ? Number(form.sector) : null, is_active: form.is_active }
    const saveRequest = () => (editingUser.id ? api.patch(`/users/${editingUser.id}/`, payload) : api.post('/users/', { ...payload, password: form.password }))
    if (await userAction.run(saveRequest, 'Usuário salvo com sucesso.')) {
      closeEditor()
      directory.reload()
    }
  }
  /**
   * Anonimiza um usuário (direito previsto na LGPD), após confirmação,
   * pois a ação não pode ser desfeita.
   */
  const anonymizeUser = async (user) => {
    if (!window.confirm(`Anonimizar ${user.name}? Esta ação não pode ser desfeita.`)) return
    if (await userAction.run(() => api.post(`/users/${user.id}/anonymize/`), 'Usuário anonimizado.')) directory.reload()
  }

  // Colunas da tabela. "Anonimizar" só aparece para usuários inativos e ainda não anonimizados.
  const columns = [
    { header: 'Usuário', render: (user) => <><strong>{user.name}</strong><small>{user.email}</small></> },
    { header: 'Setor', render: (user) => user.sector_name || '—' },
    { header: 'Perfil', render: (user) => roleLabel(user.role) },
    { header: 'Status', render: (user) => <Badge tone={user.is_active ? 'success' : 'neutral'}>{user.is_active ? 'Ativo' : 'Inativo'}</Badge> },
    {
      header: 'Ações',
      render: (user) => (
        <div className="row-actions">
          <button type="button" className="btn small" onClick={() => openEditor(user)}>Editar</button>
          {!user.is_active && !user.anonymized_at && <button type="button" className="btn small" onClick={() => anonymizeUser(user)}>Anonimizar</button>}
        </div>
      ),
    },
  ]

  return (
    <>
      <NavbarAction><button type="button" className="btn primary" onClick={() => openEditor()}><IconPlus width={16} height={16} /> Novo usuário</button></NavbarAction>
      <PageHeader title="Usuários" description="Acessos, perfis e setores. Para anonimizar, inative o usuário primeiro." />
      <ActionFeedback action={userAction} />
      <Alert>{directory.error}</Alert>
      {directory.loading && !directory.data ? <PageSkeleton /> : <Panel className="table-panel"><DataTable columns={columns} rows={directory.data?.users ?? []} /></Panel>}
      {/* Modal de criação/edição de usuário. */}
      <Modal title={editingUser?.id ? 'Editar usuário' : 'Novo usuário'} open={editingUser !== null} onClose={closeEditor}>
        <DialogForm onSubmit={saveUser} onCancel={closeEditor} busy={userAction.busy}>
          <TextField label="Nome" value={form.name} onChange={updateField('name')} required />
          <TextField label="E-mail" type="email" value={form.email} onChange={updateField('email')} required />
          <SelectField label="Perfil" options={ROLE_OPTIONS} value={form.role} onChange={updateField('role')} />
          <SelectField label="Setor" options={catalogOptions(directory.data?.sectors)} placeholder="Sem setor" value={form.sector} onChange={updateField('sector')} />
          {/* A senha provisória só é pedida na criação do usuário. */}
          {!editingUser?.id && <PasswordField label="Senha provisória" minLength={10} value={form.password} onChange={updateField('password')} required autoComplete="new-password" />}
          <CheckboxField label="Usuário ativo" checked={form.is_active} onChange={updateField('is_active')} />
        </DialogForm>
      </Modal>
    </>
  )
}

/* ================= Perfil ================= */

/**
 * Página "Meu perfil": mostra os dados do usuário logado, permite alterar o nome,
 * exportar os dados pessoais e registrar a ciência da política de privacidade (LGPD).
 */
export function ProfilePage() {
  const { user, reloadUser } = useAuth()
  const [name, setName] = useState(user.name)
  const [policyAccepted, setPolicyAccepted] = useState(false)
  const profileAction = useAction()

  /** Salva o novo nome e recarrega o usuário, para atualizar também a sidebar. */
  const saveProfile = (event) => {
    event.preventDefault()
    profileAction.run(async () => {
      await api.patch('/auth/me/', { name: name.trim() })
      await reloadUser()
    }, 'Perfil atualizado.')
  }
  /** Baixa os dados pessoais do usuário em um arquivo JSON legível (direito de portabilidade da LGPD). */
  const exportPersonalData = () => profileAction.run(async () => {
    const { data } = await api.get('/me/data-export/')
    downloadFile(JSON.stringify(data, null, 2), 'meus-dados-chamar.json', 'application/json')
  }, 'Exportação concluída.')
  /** Registra na API que o usuário leu a versão atual da política de privacidade. */
  const recordConsent = () => profileAction.run(
    () => api.post('/privacy/consent/', { policy_version: PRIVACY_POLICY_VERSION }),
    'Ciência da política registrada.',
  )

  return (
    <>
      <PageHeader title="Meu perfil" description="Seus dados e seus direitos de privacidade (LGPD)." />
      <ActionFeedback action={profileAction} />
      <div className="profile-layout">
        {/* Cartão de identificação: avatar, nome, e-mail, perfil, setor e data de cadastro. */}
        <Panel className="profile-card">
          <span className="avatar large">{initials(user.name)}</span>
          <h2>{user.name}</h2>
          <p className="muted">{user.email}</p>
          <dl className="info-list">
            <div className="info-row"><dt>Perfil</dt><dd>{roleLabel(user.role)}</dd></div>
            <div className="info-row"><dt>Setor</dt><dd>{user.sector_name || '—'}</dd></div>
            <div className="info-row"><dt>Membro desde</dt><dd>{formatDateTime(user.created_at)}</dd></div>
          </dl>
        </Panel>
        <div className="detail-column">
          {/* Edição do nome. */}
          <Panel title="Dados pessoais">
            <form className="form-stack" onSubmit={saveProfile}>
              <TextField label="Nome completo" value={name} onChange={(event) => setName(event.target.value)} required />
              <button type="submit" className="btn primary align-end" disabled={profileAction.busy}>Salvar</button>
            </form>
          </Panel>
          {/* Privacidade: exportação de dados e registro de ciência (o botão só libera após marcar a caixa). */}
          <Panel title="Privacidade">
            <p className="muted">Baixe uma cópia estruturada dos dados associados à sua conta.</p>
            <button type="button" className="btn" onClick={exportPersonalData} disabled={profileAction.busy}><IconDownload width={16} height={16} /> Exportar meus dados</button>
            <hr />
            <CheckboxField label={`Li a Política de Privacidade (versão ${PRIVACY_POLICY_VERSION}) e estou ciente do tratamento dos meus dados.`}
              checked={policyAccepted} onChange={(event) => setPolicyAccepted(event.target.checked)} />
            <button type="button" className="btn" onClick={recordConsent} disabled={!policyAccepted || profileAction.busy}>Registrar ciência</button>
          </Panel>
        </div>
      </div>
    </>
  )
}
