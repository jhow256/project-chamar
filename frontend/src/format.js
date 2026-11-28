/**
 * Constantes de domínio e funções de formatação.
 *
 * Traduz os códigos usados pela API (status, prioridades, perfis) para textos
 * em português, define a cor (tom) de cada um e formata datas, durações e nomes.
 */

/** Versão da política de privacidade aceita pelo usuário (enviada à API no aceite). */
export const PRIVACY_POLICY_VERSION = '1.0.0'

/**
 * Status possíveis de um chamado, com o rótulo exibido e o tom de cor do selo
 * (info, warning, success, neutral, danger; definidos em styles.css).
 */
export const TICKET_STATUS = {
  ABERTO: { label: 'Aberto', tone: 'info' },
  EM_ATENDIMENTO: { label: 'Em atendimento', tone: 'warning' },
  AGUARDANDO_USUARIO: { label: 'Aguardando usuário', tone: 'warning' },
  RESOLVIDO: { label: 'Resolvido', tone: 'success' },
  FECHADO: { label: 'Fechado', tone: 'neutral' },
  CANCELADO: { label: 'Cancelado', tone: 'neutral' },
}

/** Prioridades de um chamado, com rótulo e tom de cor do selo. */
export const PRIORITIES = {
  BAIXA: { label: 'Baixa', tone: 'neutral' },
  MEDIA: { label: 'Média', tone: 'info' },
  ALTA: { label: 'Alta', tone: 'warning' },
  CRITICA: { label: 'Crítica', tone: 'danger' },
}

/** Perfis de usuário e seus nomes em português. */
export const ROLES = { COLABORADOR: 'Colaborador', TECNICO: 'Técnico', ADMIN: 'Administrador' }

/** Retorna o rótulo de uma entrada, aceitando tanto texto simples quanto objeto { label }. */
const labelOf = (entry) => (typeof entry === 'string' ? entry : entry.label)

/** Converte um mapa { VALOR: rótulo } em opções de <select>. */
export const optionsFrom = (labels) => Object.entries(labels).map(([value, entry]) => ({ value, label: labelOf(entry) }))

/** Converte itens de cadastro ({ id, name }) em opções de <select>. */
export const catalogOptions = (items = []) => items.map(({ id, name }) => ({ value: id, label: name }))

// Rótulos em português para status, prioridade e perfil. Se o código for
// desconhecido, mostra o próprio código; se estiver vazio, mostra "—".
export const statusLabel = (status) => TICKET_STATUS[status]?.label ?? status ?? '—'
export const priorityLabel = (priority) => PRIORITIES[priority]?.label ?? priority ?? '—'
export const roleLabel = (role) => ROLES[role] ?? role ?? '—'

// Regras de permissão no frontend. O administrador também tem os poderes de técnico.
// A verificação definitiva continua sendo feita pela API.
export const isAdmin = (user) => user?.role === 'ADMIN'
export const isTechnician = (user) => user?.role === 'TECNICO' || isAdmin(user)

// Formata data e hora no padrão brasileiro curto (ex.: 31/12/2024 14:30).
// O formatador é criado uma vez só, pois criá-lo a cada chamada é mais lento.
const dateTimeFormatter = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' })
export const formatDateTime = (value) => (value ? dateTimeFormatter.format(new Date(value)) : '—')

/** Completa números com zero à esquerda até dois dígitos (ex.: 5 vira "05"). */
const padTwoDigits = (number) => String(number).padStart(2, '0')

/** Data local no formato AAAA-MM-DD, usado pela API. */
export const toIsoDate = (date) => `${date.getFullYear()}-${padTwoDigits(date.getMonth() + 1)}-${padTwoDigits(date.getDate())}`

/** AAAA-MM-DD para dd/mm/aaaa. */
export const formatIsoDate = (isoDate) => (isoDate ? isoDate.split('-').reverse().join('/') : '')

/**
 * Converte uma duração em segundos para texto legível (ex.: "2h 15min", "40min").
 * @param {number|null} totalSeconds Duração em segundos.
 * @returns {string} Texto formatado, ou "—" se não houver valor.
 */
export function formatDuration(totalSeconds) {
  if (totalSeconds == null) return '—'
  const totalMinutes = Math.round(totalSeconds / 60)
  const hours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  if (hours === 0) return `${minutes}min`
  return minutes ? `${hours}h ${minutes}min` : `${hours}h`
}

/**
 * Gera as iniciais do nome (primeira letra do primeiro e do último nome), usadas no avatar.
 * @param {string} fullName Nome completo.
 * @returns {string} Iniciais em maiúsculas, ou "?" se o nome estiver vazio.
 */
export function initials(fullName = '') {
  const parts = fullName.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return '?'
  const first = parts[0][0]
  const last = parts.length > 1 ? parts[parts.length - 1][0] : ''
  return (first + last).toUpperCase()
}

/** Retorna o primeiro nome de um nome completo (usado em saudações). */
export const firstName = (fullName = '') => fullName.trim().split(/\s+/)[0] ?? ''

/**
 * Textos para eventos do histórico que não mudam o status do chamado.
 * A chave é o nome do campo que a API inclui em `details` para cada tipo de evento.
 */
const HISTORY_EVENT_LABELS = {
  atribuicao: 'Responsável atribuído',
  anexo: 'Anexo enviado',
  avaliacao: 'Atendimento avaliado',
  duplicidade: 'Duplicidade confirmada',
  exclusao_logica: 'Chamado excluído',
  restauracao: 'Chamado restaurado',
}

/**
 * Descreve em uma frase um registro do histórico do chamado.
 * Ordem de verificação: abertura (sem status anterior), mudança de status,
 * edição de campos e, por fim, eventos conhecidos (atribuição, anexo etc.).
 * @param {{ previous_status: string, new_status: string, details?: object }} entry Registro da API.
 * @returns {string} Descrição do evento.
 */
export function describeHistoryEntry({ previous_status: previousStatus, new_status: newStatus, details = {} }) {
  if (!previousStatus) return 'Chamado aberto'
  if (previousStatus !== newStatus) return `${statusLabel(previousStatus)} → ${statusLabel(newStatus)}`
  if (details.campos_alterados) {
    const changedFields = Object.keys(details.campos_alterados).map((field) => field.replaceAll('_', ' '))
    return `Atualizado: ${changedFields.join(', ')}`
  }
  const eventName = Object.keys(HISTORY_EVENT_LABELS).find((name) => name in details)
  return eventName ? HISTORY_EVENT_LABELS[eventName] : 'Chamado atualizado'
}
