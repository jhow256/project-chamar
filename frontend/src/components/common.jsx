/**
 * Componentes de interface reutilizáveis.
 *
 * Reúne os blocos usados em várias páginas: alertas, cabeçalhos, painéis,
 * selos, campos de formulário, tabela, paginação, janela modal e a
 * "barreira de erro" que evita que uma falha derrube a aplicação inteira.
 */
import { Component, useEffect, useId, useRef, useState } from 'react'
import { PRIORITIES, TICKET_STATUS, priorityLabel, statusLabel } from '../format'
import { IconCalendar, IconClose, IconEye, IconEyeOff, IconLock } from './icons'

/**
 * Caixa de aviso. Não aparece se não houver conteúdo.
 * Erros usam role="alert" (anunciado na hora por leitores de tela);
 * os demais tons usam role="status" (anunciado sem interromper).
 * @param {{ tone?: 'error'|'success'|'info', children?: React.ReactNode }} props
 */
export function Alert({ tone = 'error', children }) {
  if (!children) return null
  return <div className={`alert ${tone}`} role={tone === 'error' ? 'alert' : 'status'}>{children}</div>
}

/**
 * Exibe a mensagem de sucesso e a de erro de uma ação (ver useAction).
 * @param {{ action: { notice: string, error: string } }} props Objeto retornado por useAction.
 */
export function ActionFeedback({ action }) {
  return (
    <>
      <Alert tone="success">{action.notice}</Alert>
      <Alert>{action.error}</Alert>
    </>
  )
}

/**
 * Cabeçalho de página com título, descrição opcional e botões de ação à direita.
 * @param {{ title: string, description?: string, actions?: React.ReactNode }} props
 */
export function PageHeader({ title, description, actions }) {
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {actions && <div className="page-header-actions">{actions}</div>}
    </header>
  )
}

/**
 * Painel (cartão) que agrupa um conteúdo, com título e um elemento lateral opcional.
 * @param {{ title?: string, aside?: React.ReactNode, children: React.ReactNode, className?: string }} props
 */
export function Panel({ title, aside, children, className = '' }) {
  return (
    <section className={`panel ${className}`}>
      {title && (
        <header className="panel-header">
          <h2>{title}</h2>
          {aside}
        </header>
      )}
      {children}
    </section>
  )
}

/**
 * Mensagem exibida quando uma lista não tem itens.
 * @param {{ title?: string, description?: string }} props
 */
export function EmptyState({ title = 'Nada por aqui', description }) {
  return (
    <div className="empty-state">
      <strong>{title}</strong>
      {description && <p>{description}</p>}
    </div>
  )
}

/**
 * Esqueleto de carregamento: blocos cinzas que imitam o formato da página
 * enquanto os dados chegam. O texto "Carregando…" fica visível só para leitores de tela.
 */
export function PageSkeleton() {
  return (
    <div className="page-skeleton" role="status" aria-live="polite">
      <span className="sr-only">Carregando…</span>
      <div className="sk sk-title" />
      <div className="sk sk-subtitle" />
      <div className="sk-grid">
        <div className="sk sk-card" />
        <div className="sk sk-card" />
        <div className="sk sk-card" />
      </div>
    </div>
  )
}

// Selos coloridos. `Badge` é o genérico; `StatusBadge` e `PriorityBadge` buscam
// o rótulo e a cor correspondentes em format.js.
export const Badge = ({ tone = 'neutral', children }) => <span className={`badge tone-${tone}`}>{children}</span>
export const StatusBadge = ({ status }) => <Badge tone={TICKET_STATUS[status]?.tone}>{statusLabel(status)}</Badge>
export const PriorityBadge = ({ priority }) => <Badge tone={PRIORITIES[priority]?.tone}>{priorityLabel(priority)}</Badge>

/**
 * Campo com rótulo. Aceita ícone à esquerda e um botão à direita (ex.: mostrar senha).
 * Com `multiline`, vira uma área de texto (<textarea>). As demais props vão para o campo.
 * @param {{ label: string, icon?: Function, trailing?: React.ReactNode, multiline?: boolean, className?: string }} props
 */
export function TextField({ label, icon: Icon, trailing, multiline = false, className = '', ...inputProps }) {
  const InputTag = multiline ? 'textarea' : 'input'
  return (
    <label className={`field ${className}`}>
      <span>{label}</span>
      {/* As classes has-icon e has-action ajustam o espaçamento interno do campo no CSS. */}
      <div className={`input-icon${Icon ? ' has-icon' : ''}${trailing ? ' has-action' : ''}`}>
        {Icon && <Icon width={16} height={16} />}
        <InputTag {...inputProps} />
        {trailing}
      </div>
    </label>
  )
}

/**
 * Campo de senha com botão para mostrar ou ocultar o texto digitado.
 * @param {{ label?: string }} props Demais props vão para o <input>.
 */
export function PasswordField({ label = 'Senha', ...inputProps }) {
  const [visible, setVisible] = useState(false)
  const toggleLabel = visible ? 'Ocultar senha' : 'Mostrar senha'
  const toggleButton = (
    <button type="button" className="input-action" onClick={() => setVisible((current) => !current)} aria-label={toggleLabel} title={toggleLabel}>
      {visible ? <IconEyeOff width={16} height={16} /> : <IconEye width={16} height={16} />}
    </button>
  )
  return <TextField label={label} icon={IconLock} type={visible ? 'text' : 'password'} trailing={toggleButton} {...inputProps} />
}

/**
 * Lista de seleção com rótulo. Se `placeholder` for informado, adiciona uma
 * primeira opção vazia (por exemplo, "Todos" ou "Selecione").
 * @param {{ label: string, options: {value: string, label: string}[], placeholder?: string, className?: string }} props
 */
export function SelectField({ label, options, placeholder, className = '', ...selectProps }) {
  return (
    <label className={`field ${className}`}>
      <span>{label}</span>
      <select {...selectProps}>
        {placeholder !== undefined && <option value="">{placeholder}</option>}
        {options.map(({ value, label: optionLabel }) => <option key={value} value={value}>{optionLabel}</option>)}
      </select>
    </label>
  )
}

/* ---- Campo de data digitável (dd/mm/aaaa) ---- */

/** Quantidade de dígitos de uma data completa (ddmmaaaa). */
const DATE_DIGIT_COUNT = 8
/** Posição do cursor (no texto mascarado) logo após cada quantidade de dígitos. */
const CARET_AFTER_DIGITS = [0, 1, 2, 4, 5, 7, 8, 9, 10]

/** Insere as barras automaticamente: "13112026" vira "13/11/2026". */
function maskDateDigits(digits) {
  return [digits.slice(0, 2), digits.slice(2, 4), digits.slice(4, 8)].filter(Boolean).join('/')
}

/** Quantos dígitos existem antes de uma posição do texto mascarado. */
const digitsBefore = (maskedText, position) => maskedText.slice(0, position).replace(/\D/g, '').length

/**
 * "dd/mm/aaaa" completo e existente no calendário vira "AAAA-MM-DD"; caso contrário, ''.
 * A checagem com `Date` rejeita datas como 31/02, que o JavaScript "corrigiria" para março.
 */
function parseTypedDate(maskedText) {
  const match = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(maskedText)
  if (!match) return ''
  const [, day, month, year] = match.map(Number)
  const date = new Date(year, month - 1, day)
  const existsInCalendar = date.getFullYear() === year && date.getMonth() === month - 1 && date.getDate() === day
  return existsInCalendar ? `${match[3]}-${match[2]}-${match[1]}` : ''
}

/**
 * Data digitável: aceita a data inteira de uma vez (digitada ou colada), põe as barras sozinho
 * e, ao apagar, remove um dígito por vez, pulando as barras.
 * `onChange` recebe 'AAAA-MM-DD' quando a data está completa e válida, ou '' enquanto incompleta.
 * @param {{ label: string, value: string, onChange: (isoDate: string) => void }} props
 */
export function DateField({ label, value, onChange, ...inputProps }) {
  const inputRef = useRef(null)
  // Guarda só os dígitos digitados, na ordem ddmmaaaa. O valor inicial "AAAA-MM-DD" é convertido para esse formato.
  const [digits, setDigits] = useState(() => value.replaceAll('-', '').replace(/^(\d{4})(\d{2})(\d{2})$/, '$3$2$1'))
  const maskedText = maskDateDigits(digits)
  const incompleteOrInvalid = digits.length > 0 && !parseTypedDate(maskedText)

  /**
   * Atualiza os dígitos, avisa o componente pai e reposiciona o cursor.
   * O reposicionamento espera o próximo quadro, depois que o React atualizar o campo.
   */
  const updateDigits = (nextDigits, caretDigitCount) => {
    const limitedDigits = nextDigits.slice(0, DATE_DIGIT_COUNT)
    setDigits(limitedDigits)
    onChange(parseTypedDate(maskDateDigits(limitedDigits)))
    const caret = CARET_AFTER_DIGITS[Math.min(caretDigitCount, limitedDigits.length)]
    requestAnimationFrame(() => inputRef.current?.setSelectionRange(caret, caret))
  }

  /** Apaga um dígito por vez: Backspace remove o anterior ao cursor e Delete o seguinte, ignorando as barras. */
  const handleKeyDown = (event) => {
    if (event.key !== 'Backspace' && event.key !== 'Delete') return
    event.preventDefault()
    const { selectionStart, selectionEnd } = event.currentTarget
    const firstDigit = digitsBefore(maskedText, selectionStart)
    const lastDigit = digitsBefore(maskedText, selectionEnd)
    // Com um trecho selecionado, apaga todos os dígitos da seleção.
    if (firstDigit !== lastDigit) {
      updateDigits(digits.slice(0, firstDigit) + digits.slice(lastDigit), firstDigit)
    } else if (event.key === 'Backspace' && firstDigit > 0) {
      updateDigits(digits.slice(0, firstDigit - 1) + digits.slice(firstDigit), firstDigit - 1)
    } else if (event.key === 'Delete' && firstDigit < digits.length) {
      updateDigits(digits.slice(0, firstDigit) + digits.slice(firstDigit + 1), firstDigit)
    }
  }

  /** Digitação e colagem: mantém só os números e reaplica as barras. */
  const handleChange = (event) => {
    const typedDigits = event.target.value.replace(/\D/g, '')
    updateDigits(typedDigits, digitsBefore(event.target.value, event.target.selectionStart))
  }

  return (
    <label className="field">
      <span>{label}</span>
      <div className="input-icon has-icon">
        <IconCalendar width={16} height={16} />
        {/* inputMode="numeric" abre o teclado numérico no celular; aria-invalid sinaliza data incompleta ou inexistente. */}
        <input ref={inputRef} type="text" inputMode="numeric" autoComplete="off" placeholder="dd/mm/aaaa" maxLength={10}
          value={maskedText} onKeyDown={handleKeyDown} onChange={handleChange} aria-invalid={incompleteOrInvalid || undefined} {...inputProps} />
      </div>
    </label>
  )
}

/**
 * Caixa de seleção (checkbox) com texto ao lado.
 * @param {{ label: React.ReactNode }} props Demais props vão para o <input>.
 */
export function CheckboxField({ label, ...inputProps }) {
  return (
    <label className="checkbox-field">
      <input type="checkbox" {...inputProps} />
      <span>{label}</span>
    </label>
  )
}

/**
 * Tabela genérica: cada coluna define o cabeçalho e como renderizar a célula.
 * O cabeçalho também serve de chave da coluna, por isso deve ser único.
 * @param {{ columns: {header: string, render: (row: object) => React.ReactNode}[], rows: object[], rowKey?: (row: object) => string|number }} props
 */
export function DataTable({ columns, rows, rowKey = (row) => row.id }) {
  return (
    <div className="table-wrapper">
      <table>
        <thead>
          <tr>{columns.map((column) => <th key={column.header}>{column.header}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)}>
              {columns.map((column) => <td key={column.header}>{column.render(row)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/**
 * Rodapé de paginação com total de registros e botões Anterior/Próxima,
 * desabilitados na primeira e na última página.
 * @param {{ page: number, totalPages: number, totalItems: number, onChange: (page: number) => void }} props
 */
export function Pagination({ page, totalPages, totalItems, onChange }) {
  return (
    <footer className="pagination">
      <span>{totalItems} registro(s)</span>
      <div>
        <button type="button" className="btn small" disabled={page <= 1} onClick={() => onChange(page - 1)}>Anterior</button>
        <span>Página {page} de {totalPages}</span>
        <button type="button" className="btn small" disabled={page >= totalPages} onClick={() => onChange(page + 1)}>Próxima</button>
      </div>
    </footer>
  )
}

/**
 * Janela modal (diálogo) sobre a página. Fecha com Esc, com o botão "Fechar"
 * ou com clique no fundo escurecido.
 * @param {{ title: string, open: boolean, onClose: () => void, children: React.ReactNode }} props
 */
export function Modal({ title, open, onClose, children }) {
  // Identificador único que liga o título ao diálogo para leitores de tela (aria-labelledby).
  const titleId = useId()
  // Enquanto o modal está aberto, a tecla Esc o fecha.
  useEffect(() => {
    if (!open) return undefined
    const closeOnEscape = (event) => event.key === 'Escape' && onClose()
    document.addEventListener('keydown', closeOnEscape)
    return () => document.removeEventListener('keydown', closeOnEscape)
  }, [open, onClose])

  if (!open) return null
  return (
    // Clique no fundo fecha o modal; dentro da janela, o clique é interrompido para não fechá-la.
    <div className="modal-backdrop" onMouseDown={onClose}>
      <section className="modal" role="dialog" aria-modal="true" aria-labelledby={titleId} onMouseDown={(event) => event.stopPropagation()}>
        <header className="panel-header">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Fechar"><IconClose /></button>
        </header>
        {children}
      </section>
    </div>
  )
}

/**
 * Formulário padrão de diálogo: campos + botões Cancelar/Salvar.
 * Impede o recarregamento da página no envio e desabilita o botão enquanto salva.
 * @param {{ onSubmit: () => void, onCancel: () => void, busy?: boolean, submitLabel?: string, children: React.ReactNode }} props
 */
export function DialogForm({ onSubmit, onCancel, busy, submitLabel = 'Salvar', children }) {
  const handleSubmit = (event) => {
    event.preventDefault()
    onSubmit()
  }
  return (
    <form className="form-stack" onSubmit={handleSubmit}>
      {children}
      <div className="form-actions">
        <button type="button" className="btn" onClick={onCancel}>Cancelar</button>
        <button type="submit" className="btn primary" disabled={busy}>{busy ? 'Salvando…' : submitLabel}</button>
      </div>
    </form>
  )
}

/**
 * Barreira de erro: captura falhas inesperadas na renderização dos componentes
 * filhos e mostra uma tela amigável com botão para recarregar, em vez de deixar
 * a página em branco. Precisa ser um componente de classe, pois o React só
 * oferece esse recurso por meio de `getDerivedStateFromError`.
 */
export class ErrorBoundary extends Component {
  state = { hasError: false }

  /** Chamado pelo React quando um filho lança erro; ativa a tela de falha. */
  static getDerivedStateFromError() {
    return { hasError: true }
  }

  render() {
    if (!this.state.hasError) return this.props.children
    return (
      <main className="public-page">
        <section className="public-card">
          <h1>Algo não saiu como esperado</h1>
          <p>A interface encontrou um erro inesperado. Seus dados não foram alterados.</p>
          <button type="button" className="btn primary" onClick={() => window.location.assign('/')}>Recarregar</button>
        </section>
      </main>
    )
  }
}
