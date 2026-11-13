/**
 * Tema visual (claro ou escuro).
 *
 * Guarda a preferência do usuário no navegador, aplica o tema na página e
 * oferece o botão de troca, com uma animação circular que "revela" o novo tema
 * a partir do botão clicado (quando o navegador suporta).
 */
import { createContext, useCallback, useContext, useState } from 'react'
import { flushSync } from 'react-dom'
import { IconMoon, IconSun } from './components/icons'
import { prefersReducedMotion } from './motion'

// Chave usada no localStorage (a mesma lida pelo script do index.html) e o contexto do tema.
const THEME_STORAGE_KEY = 'tema'
const ThemeContext = createContext(null)

/**
 * Lê o tema salvo no navegador. Usa "claro" como padrão ou se o localStorage
 * estiver indisponível (por exemplo, em navegação privada com bloqueio).
 * @returns {'claro'|'escuro'}
 */
function readStoredTheme() {
  try {
    return localStorage.getItem(THEME_STORAGE_KEY) === 'escuro' ? 'escuro' : 'claro'
  } catch {
    return 'claro'
  }
}

/**
 * Aplica o tema no elemento <html> (atributo data-tema, usado pelo CSS, e
 * color-scheme, usado pelos controles nativos do navegador) e salva a escolha.
 * @param {'claro'|'escuro'} theme
 */
function applyThemeToDocument(theme) {
  const html = document.documentElement
  html.dataset.tema = theme
  html.style.colorScheme = theme === 'escuro' ? 'dark' : 'light'
  try {
    localStorage.setItem(THEME_STORAGE_KEY, theme)
  } catch {
    /* localStorage indisponível: o tema vale só nesta visita. */
  }
}

/**
 * Posiciona o círculo de revelação no centro do botão clicado, com raio suficiente para cobrir a tela.
 * Os valores são passados ao CSS por variáveis (--origem-x, --origem-y, --raio-final),
 * e a classe `trocando-tema` ativa a animação definida em styles.css.
 * @param {HTMLElement} button Botão que disparou a troca de tema.
 */
function prepareRevealCircle(button) {
  const { left, top, width, height } = button.getBoundingClientRect()
  const centerX = left + width / 2
  const centerY = top + height / 2
  const radius = Math.hypot(Math.max(centerX, window.innerWidth - centerX), Math.max(centerY, window.innerHeight - centerY))
  const html = document.documentElement
  html.style.setProperty('--origem-x', `${centerX}px`)
  html.style.setProperty('--origem-y', `${centerY}px`)
  html.style.setProperty('--raio-final', `${radius}px`)
  html.classList.add('trocando-tema')
}

/**
 * Provedor do tema. Disponibiliza o tema atual e a função de troca para os componentes.
 * @param {{ children: React.ReactNode }} props
 */
export function ThemeProvider({ children }) {
  const [theme, setTheme] = useState(readStoredTheme)

  /**
   * Alterna entre claro e escuro. Se o navegador suporta View Transitions e o
   * usuário não pediu redução de movimento, anima a troca; caso contrário, troca direto.
   * `flushSync` garante que o React atualize a tela dentro da transição.
   */
  const toggleTheme = useCallback((event) => {
    const nextTheme = document.documentElement.dataset.tema === 'escuro' ? 'claro' : 'escuro'
    const switchTheme = () => {
      flushSync(() => setTheme(nextTheme))
      applyThemeToDocument(nextTheme)
    }
    const button = event?.currentTarget
    if (!document.startViewTransition || !button || prefersReducedMotion()) {
      switchTheme()
      return
    }
    prepareRevealCircle(button)
    // Ao fim da animação, remove a classe que a controlava.
    document.startViewTransition(switchTheme).finished.finally(() => {
      document.documentElement.classList.remove('trocando-tema')
    })
  }, [])

  return <ThemeContext.Provider value={{ theme, toggleTheme }}>{children}</ThemeContext.Provider>
}

/**
 * Hook de acesso ao tema.
 * @returns {{ theme: 'claro'|'escuro', toggleTheme: Function }}
 */
export const useTheme = () => useContext(ThemeContext)

/**
 * Botão de tema: mostra o tema atual (sol no claro, lua no escuro).
 * O rótulo acessível descreve a ação que o clique vai executar.
 * @param {{ className?: string }} props Classes CSS extras.
 */
export function ThemeToggleButton({ className = '' }) {
  const { theme, toggleTheme } = useTheme()
  const label = `Mudar para tema ${theme === 'escuro' ? 'claro' : 'escuro'}`
  const Icon = theme === 'escuro' ? IconMoon : IconSun
  return (
    <button type="button" className={`navbar-btn ${className}`} onClick={toggleTheme} aria-label={label} title={label}>
      <Icon />
    </button>
  )
}
