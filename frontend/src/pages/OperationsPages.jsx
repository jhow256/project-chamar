/**
 * Páginas de operação da equipe técnica e da administração:
 * - Triagem (técnicos e administradores): fila de prioridade montada com heap,
 *   sugestões de chamados duplicados (coeficiente de Jaccard) e grupos de
 *   duplicados confirmados (Union-Find);
 * - Auditoria (administradores): consulta da trilha de auditoria.
 */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, rowsOf, useAction, useResource } from '../api'
import { formatDateTime } from '../format'
import {
  ActionFeedback, Alert, Badge, DataTable, EmptyState, PageHeader, PageSkeleton, Pagination, Panel, PriorityBadge, SelectField, StatusBadge, TextField,
} from '../components/common'
import { IconRefresh } from '../components/icons'

/* ================= Triagem ================= */

/** Abas da página de triagem: identificador e rótulo do botão. */
const TRIAGE_TABS = [
  ['fila', 'Fila de prioridade'],
  ['sugestoes', 'Possíveis duplicados'],
  ['grupos', 'Grupos de duplicados'],
]
/** Opções de semelhança mínima para as sugestões de duplicidade (0,1 a 1). */
const SCORE_OPTIONS = [0.2, 0.3, 0.4, 0.5, 0.7].map((score) => ({ value: String(score), label: `${Math.round(score * 100)}% ou mais` }))

/**
 * Link para o detalhe do chamado com número e título, usado nas três abas.
 * @param {{ ticket: object }} props
 */
function TicketCell({ ticket }) {
  return <Link className="ticket-link" to={`/chamados/${ticket.id}`}><strong>{ticket.number}</strong><span>{ticket.title}</span></Link>
}

/**
 * Aba "Fila de prioridade": mostra a ordem sugerida de atendimento.
 * Chamados ativos vêm primeiro, da prioridade mais alta para a mais baixa;
 * no empate, o mais recente. A ordem é calculada no backend com um heap.
 */
function PriorityQueueTab() {
  const [limit, setLimit] = useState('10')
  const queue = useResource(() => api.get('/tickets/priority-queue/', { params: { limit } }).then(({ data }) => data), [limit])
  const columns = [
    { header: 'Posição', render: (ticket) => <strong>{ticket.queue_position}º</strong> },
    { header: 'Chamado', render: (ticket) => <TicketCell ticket={ticket} /> },
    { header: 'Prioridade', render: (ticket) => <PriorityBadge priority={ticket.priority} /> },
    { header: 'Status', render: (ticket) => <StatusBadge status={ticket.status} /> },
    { header: 'Setor', render: (ticket) => ticket.sector_name },
    { header: 'Responsável', render: (ticket) => ticket.technician_name || 'Não atribuído' },
    { header: 'Aberto em', render: (ticket) => formatDateTime(ticket.created_at) },
  ]
  const rows = queue.data?.results ?? []
  return (
    <>
      <Panel className="filter-bar">
        <p className="muted">Ordem sugerida de atendimento: prioridade final mais alta primeiro e, na mesma prioridade, o chamado mais recente.
          Resolvidos, fechados e cancelados ficam no fim. Total na fila: <strong>{queue.data?.count ?? 0}</strong>.</p>
        <div className="filter-grid">
          <SelectField label="Mostrar" options={[5, 10, 20, 50].map((value) => ({ value: String(value), label: `${value} primeiros` }))}
            value={limit} onChange={(event) => setLimit(event.target.value)} />
        </div>
        <button type="button" className="btn small" onClick={queue.reload}><IconRefresh width={16} height={16} /> Atualizar</button>
      </Panel>
      <Alert>{queue.error}</Alert>
      {queue.loading && !queue.data ? <PageSkeleton /> : rows.length === 0
        ? <EmptyState title="Fila vazia" description="Não há chamados para atender." />
        : <Panel className="table-panel"><DataTable columns={columns} rows={rows} /></Panel>}
    </>
  )
}

/**
 * Aba "Possíveis duplicados": pares de chamados ativos com textos parecidos.
 * Nada é confirmado automaticamente: o técnico decide em cada par.
 * @param {{ onConfirmed: () => void }} props Chamado após confirmar, para atualizar os grupos.
 */
function DuplicateCandidatesTab({ onConfirmed }) {
  const [minScore, setMinScore] = useState('0.3')
  const confirmation = useAction()
  const candidates = useResource(
    () => api.get('/tickets/duplicate-candidates/', { params: { limit: 20, min_score: minScore } }).then(({ data }) => data),
    [minScore],
  )
  /** Confirma que o chamado mais recente do par duplica o mais antigo (que vira o principal). */
  const confirmPair = async (pair) => {
    const question = `Confirmar que ${pair.possible_duplicate.number} é duplicado de ${pair.ticket.number}? A confirmação fica registrada no histórico e não pode ser desfeita.`
    if (!window.confirm(question)) return
    const confirmed = await confirmation.run(
      () => api.post(`/tickets/${pair.ticket.id}/confirm-duplicate/`, { duplicate_ticket_id: pair.possible_duplicate.id }),
      `Duplicidade confirmada: ${pair.possible_duplicate.number} → ${pair.ticket.number}.`,
    )
    if (confirmed) {
      candidates.reload()
      onConfirmed()
    }
  }
  const pairs = candidates.data?.results ?? []
  return (
    <>
      <Panel className="filter-bar">
        <p className="muted">Sugestões calculadas pela semelhança entre título e descrição (coeficiente de Jaccard) dos 200 chamados ativos mais recentes.
          Pares já agrupados não aparecem.</p>
        <div className="filter-grid">
          <SelectField label="Semelhança mínima" options={SCORE_OPTIONS} value={minScore} onChange={(event) => setMinScore(event.target.value)} />
        </div>
        <button type="button" className="btn small" onClick={candidates.reload}><IconRefresh width={16} height={16} /> Atualizar</button>
      </Panel>
      <ActionFeedback action={confirmation} />
      <Alert>{candidates.error}</Alert>
      {candidates.loading && !candidates.data ? <PageSkeleton /> : pairs.length === 0
        ? <EmptyState title="Nenhuma sugestão" description="Não há pares de chamados parecidos com a semelhança escolhida." />
        : (
          <div className="triage-pairs">
            {pairs.map((pair) => (
              <Panel key={`${pair.ticket.id}-${pair.possible_duplicate.id}`} title={`Semelhança de ${Math.round(pair.score * 100)}%`}
                aside={<button type="button" className="btn small primary" disabled={confirmation.busy} onClick={() => confirmPair(pair)}>Confirmar duplicidade</button>}>
                <div className="pair-grid">
                  <div><small className="muted">Chamado principal (mais antigo)</small><TicketCell ticket={pair.ticket} /><StatusBadge status={pair.ticket.status} /></div>
                  <div><small className="muted">Possível duplicado (mais recente)</small><TicketCell ticket={pair.possible_duplicate} /><StatusBadge status={pair.possible_duplicate.status} /></div>
                </div>
                <p className="muted">Palavras em comum: {pair.common_terms.join(', ')}</p>
              </Panel>
            ))}
          </div>
        )}
    </>
  )
}

/**
 * Aba "Grupos de duplicados": conjuntos de chamados ligados por confirmações,
 * calculados no backend com Union-Find (a-b e b-c formam um só grupo).
 * @param {{ version: number }} props Muda a cada confirmação, forçando a recarga.
 */
function DuplicateGroupsTab({ version }) {
  const groups = useResource(() => api.get('/tickets/duplicate-groups/').then(({ data }) => rowsOf(data)), [version])
  const rows = groups.data ?? []
  return (
    <>
      <Alert>{groups.error}</Alert>
      {groups.loading && !groups.data ? <PageSkeleton /> : rows.length === 0
        ? <EmptyState title="Nenhum grupo" description="Ainda não há duplicidades confirmadas." />
        : rows.map((group) => (
          <Panel key={group.main_ticket_id} title={`Grupo de ${group.size} chamados`} aside={<Badge tone="info">Principal: {group.tickets[0].number}</Badge>}>
            <ul className="group-list">
              {group.tickets.map((ticket) => (
                <li key={ticket.id}><TicketCell ticket={ticket} /><StatusBadge status={ticket.status} /><small>{formatDateTime(ticket.created_at)}</small></li>
              ))}
            </ul>
          </Panel>
        ))}
    </>
  )
}

/** Página de triagem: reúne as três ferramentas em abas. */
export function TriagePage() {
  const [tab, setTab] = useState('fila')
  // Contador incrementado a cada duplicidade confirmada, para recarregar a aba de grupos.
  const [groupsVersion, setGroupsVersion] = useState(0)
  return (
    <>
      <PageHeader title="Triagem" description="Ordem de atendimento e controle de chamados duplicados." />
      <div className="tab-bar" role="tablist">
        {TRIAGE_TABS.map(([id, label]) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} className={`btn small ${tab === id ? 'primary' : ''}`} onClick={() => setTab(id)}>{label}</button>
        ))}
      </div>
      {tab === 'fila' && <PriorityQueueTab />}
      {tab === 'sugestoes' && <DuplicateCandidatesTab onConfirmed={() => setGroupsVersion((version) => version + 1)} />}
      {tab === 'grupos' && <DuplicateGroupsTab version={groupsVersion} />}
    </>
  )
}

/* ================= Auditoria ================= */

/** Ações registradas pelo backend e sua descrição em português. */
const AUDIT_ACTIONS = {
  LOGIN: 'Login', LOGIN_FAILED: 'Falha de login', LOGIN_BLOCKED: 'Login bloqueado', LOGOUT: 'Logout',
  PASSWORD_RESET_COMPLETED: 'Senha redefinida', PROFILE_UPDATED: 'Perfil atualizado', PERSONAL_DATA_EXPORTED: 'Dados pessoais exportados',
  CONSENT_RECORDED: 'Ciência da política', USER_CREATED: 'Usuário criado', USER_UPDATED: 'Usuário alterado', USER_ANONYMIZED: 'Usuário anonimizado',
  TICKET_CREATED: 'Chamado aberto', TICKET_UPDATED: 'Chamado editado', TICKET_ASSIGNED: 'Chamado assumido', TICKET_STATUS_CHANGED: 'Status alterado',
  TICKET_RESOLVED: 'Chamado resolvido', TICKET_DELETED: 'Chamado excluído', TICKET_RESTORED: 'Chamado restaurado', TICKET_RATED: 'Atendimento avaliado',
  TICKET_DUPLICATE_CONFIRMED: 'Duplicidade confirmada', ATTACHMENT_UPLOADED: 'Anexo enviado',
  CATEGORY_CREATED: 'Categoria criada', CATEGORY_UPDATED: 'Categoria alterada', SECTOR_CREATED: 'Setor criado', SECTOR_UPDATED: 'Setor alterado',
  EQUIPMENT_TYPE_CREATED: 'Tipo de equipamento criado', EQUIPMENT_TYPE_UPDATED: 'Tipo de equipamento alterado',
}
const AUDIT_ACTION_OPTIONS = Object.entries(AUDIT_ACTIONS).map(([value, label]) => ({ value, label })).sort((a, b) => a.label.localeCompare(b.label))
const LOGS_PER_PAGE = 20

/** Página de auditoria (somente administradores): quem fez o quê, sobre qual recurso e quando. */
export function AuditLogPage() {
  const [action, setAction] = useState('')
  const [resource, setResource] = useState('')
  const [page, setPage] = useState(1)
  const logs = useResource(
    () => api.get('/audit/logs/', { params: { action: action || undefined, search: resource || undefined, page, page_size: LOGS_PER_PAGE } }).then(({ data }) => data),
    [action, resource, page],
  )
  const rows = logs.data?.results ?? []
  const totalPages = Math.max(1, Math.ceil((logs.data?.count ?? 0) / LOGS_PER_PAGE))
  const columns = [
    { header: 'Quando', render: (log) => formatDateTime(log.created_at) },
    { header: 'Ação', render: (log) => <><strong>{AUDIT_ACTIONS[log.action] ?? log.action}</strong><small>{log.action}</small></> },
    { header: 'Usuário', render: (log) => log.user_name || 'Anônimo' },
    { header: 'Recurso', render: (log) => <code>{log.resource}</code> },
    { header: 'Detalhes', render: (log) => (Object.keys(log.details ?? {}).length ? <code className="audit-details">{JSON.stringify(log.details)}</code> : '—') },
    // O IP nunca é gravado: só o início do hash com salt, que permite correlacionar eventos.
    { header: 'Origem (hash do IP)', render: (log) => (log.ip_hash ? <code title={log.ip_hash}>{log.ip_hash.slice(0, 12)}…</code> : '—') },
  ]
  return (
    <>
      <PageHeader title="Auditoria" description="Registro imutável das ações executadas no sistema. O IP é guardado apenas como hash (LGPD)." />
      <Panel className="filter-bar">
        <div className="filter-grid">
          <SelectField label="Ação" options={AUDIT_ACTION_OPTIONS} placeholder="Todas" value={action} onChange={(event) => { setAction(event.target.value); setPage(1) }} />
          <TextField label="Recurso" placeholder="Ex.: ticket:42" value={resource} onChange={(event) => { setResource(event.target.value.trim()); setPage(1) }} />
        </div>
      </Panel>
      <Alert>{logs.error}</Alert>
      {logs.loading && !logs.data ? <PageSkeleton /> : rows.length === 0
        ? <EmptyState title="Nenhum registro" description="Nenhuma ação corresponde aos filtros." />
        : (
          <Panel className="table-panel">
            <DataTable columns={columns} rows={rows} />
            <Pagination page={page} totalPages={totalPages} totalItems={logs.data?.count ?? 0} onChange={setPage} />
          </Panel>
        )}
    </>
  )
}
