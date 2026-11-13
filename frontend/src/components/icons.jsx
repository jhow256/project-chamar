/**
 * Biblioteca de ícones SVG da aplicação.
 *
 * Os ícones são desenhados no próprio código (sem imagens externas), o que
 * permite mudar cor e tamanho pelo CSS e evita depender de pacotes de ícones.
 */

/**
 * Atributos comuns a todos os ícones: tamanho padrão de 18px, área de desenho
 * 24x24, apenas contorno (sem preenchimento) na cor do texto ao redor.
 * `aria-hidden` e `focusable: false` fazem leitores de tela e o Tab ignorarem
 * o ícone, que é apenas decorativo.
 */
const baseIconProps = {
  width: 18,
  height: 18,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.8,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
  'aria-hidden': true,
  focusable: false,
}

/**
 * Cria um componente de ícone a partir das formas SVG informadas.
 * Ícones SVG de traço: herdam a cor do texto via currentColor.
 * As props recebidas (por exemplo, width e height) sobrescrevem os valores padrão.
 * @param {React.ReactNode} shapes Elementos SVG (path, circle, rect) que formam o desenho.
 * @returns {(props: object) => JSX.Element} Componente do ícone.
 */
function createIcon(shapes) {
  return function Icon(props) {
    return <svg {...baseIconProps} {...props}>{shapes}</svg>
  }
}

// Ícones de interface: menu, tema, sessão, usuário, formulários e ações.
export const IconMenu = createIcon(<path d="M4 6h16M4 12h16M4 18h16" />)
export const IconSun = createIcon(<><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" /></>)
export const IconMoon = createIcon(<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />)
export const IconLogout = createIcon(<><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" /><path d="M16 17l5-5-5-5M21 12H9" /></>)
export const IconUser = createIcon(<><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" /><circle cx="12" cy="7" r="4" /></>)
export const IconUsers = createIcon(<><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" /><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" /></>)
export const IconMail = createIcon(<><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 7l9 6 9-6" /></>)
export const IconLock = createIcon(<><rect x="3" y="11" width="18" height="11" rx="2" /><path d="M7 11V7a5 5 0 0 1 10 0v4" /></>)
export const IconEye = createIcon(<><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7z" /><circle cx="12" cy="12" r="3" /></>)
export const IconEyeOff = createIcon(<><path d="M17.94 17.94A10.1 10.1 0 0 1 12 19c-6.4 0-10-7-10-7a18 18 0 0 1 5.06-5.94M9.9 4.24A9 9 0 0 1 12 4c6.4 0 10 7 10 7a18 18 0 0 1-2.16 3.19M9.88 9.88a3 3 0 1 0 4.24 4.24M2 2l20 20" /></>)
export const IconArrowRight = createIcon(<path d="M5 12h14M13 6l6 6-6 6" />)
export const IconCheck = createIcon(<path d="M5 12.5l4.5 4.5L19 7.5" />)
export const IconPlus = createIcon(<path d="M12 5v14M5 12h14" />)
export const IconClose = createIcon(<path d="M18 6L6 18M6 6l12 12" />)
export const IconSearch = createIcon(<><circle cx="11" cy="11" r="7" /><path d="M21 21l-4.3-4.3" /></>)
export const IconDownload = createIcon(<path d="M12 3v12M7 10l5 5 5-5M5 21h14" />)
export const IconPaperclip = createIcon(<path d="M21 11.5l-8.6 8.6a5 5 0 0 1-7.1-7.1l8.6-8.6a3.3 3.3 0 0 1 4.7 4.7l-8.6 8.6a1.7 1.7 0 0 1-2.4-2.4L15.6 7" />)
// Ícones das seções do menu e dos indicadores: chamados, painel, setores, categorias etc.
export const IconTicket = createIcon(<><path d="M3 9a3 3 0 0 0 0 6v3a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1v-3a3 3 0 0 1 0-6V6a1 1 0 0 0-1-1H4a1 1 0 0 0-1 1z" /><path d="M13 5v2M13 11v2M13 17v2" /></>)
export const IconChart = createIcon(<path d="M3 3v18h18M7 15l4-4 3 3 5-6" />)
export const IconBuilding = createIcon(<><rect x="4" y="3" width="16" height="18" rx="2" /><path d="M9 7h1M14 7h1M9 11h1M14 11h1M9 15h1M14 15h1M10 21v-3h4v3" /></>)
export const IconTag = createIcon(<><path d="M20.6 13.4l-7.2 7.2a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z" /><circle cx="7.5" cy="7.5" r="1.5" /></>)
export const IconCalendar = createIcon(<><rect x="3" y="4" width="18" height="18" rx="2" /><path d="M16 2v4M8 2v4M3 10h18" /></>)
export const IconRefresh = createIcon(<path d="M21 12a9 9 0 0 1-15.5 6.2L3 16M3 12a9 9 0 0 1 15.5-6.2L21 8M21 3v5h-5M3 21v-5h5" />)
export const IconShield = createIcon(<><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /><path d="M9 12l2 2 4-4" /></>)
export const IconClock = createIcon(<><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>)

/**
 * Marca própria do Chamar: balão de conversa com sinal de confirmação (desenho original, sem imagem de terceiros).
 * Diferente dos outros ícones, é preenchida. O balão usa a cor do texto e o sinal
 * de confirmação usa a cor da marca (--brand-900), para contrastar com o balão.
 * @param {{ size?: number }} props Tamanho em pixels; demais props vão para o <svg>.
 */
export function ChamarMark({ size = 32, ...props }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden focusable={false} {...props}>
      {/* Corpo do balão, a ponta inferior e o sinal de confirmação. */}
      <rect x="2" y="3" width="28" height="22" rx="7" fill="currentColor" />
      <path d="M9 25l-1 5 7-5" fill="currentColor" />
      <path d="M10 14.5l4 4 8-8" stroke="var(--brand-900)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

// Ícone de monitor, usado no cadastro de tipos de equipamento.
export const IconMonitor = createIcon(<><rect x="2" y="4" width="20" height="13" rx="2" /><path d="M8 21h8M12 17v4" /></>)
