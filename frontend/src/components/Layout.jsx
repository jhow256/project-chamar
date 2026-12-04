/**
 * Estrutura visual da área logada.
 *
 * Monta a barra superior (navbar), o menu lateral (sidebar), a área de conteúdo
 * com animação de troca de página e o rodapé. Em telas largas a sidebar fica
 * fixa e pode ser recolhida; em telas estreitas ela vira uma gaveta deslizante.
 */
import { createContext, useContext, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { NavLink, useLocation, useNavigate, useOutlet } from 'react-router-dom'
import { AnimatePresence, motion } from 'motion/react'
import { useAuth } from '../auth'
import { initials, isAdmin, isTechnician, roleLabel } from '../format'
import { pageTransition, snappySpring, softSpring } from '../motion'
import { ThemeToggleButton } from '../theme'
import { ChamarMark, IconBuilding, IconChart, IconClock, IconLogout, IconMenu, IconMonitor, IconPlus, IconShield, IconTag, IconTicket, IconUser, IconUsers } from './icons'

/** Acima desta largura a sidebar fica fixa; até ela, vira gaveta. */
const DRAWER_BREAKPOINT_PX = 1200
/** Largura da sidebar em pixels: aberta (com textos) e recolhida (só ícones). */
const SIDEBAR_WIDTH = { expanded: 240, collapsed: 68 }
/** Chave do localStorage que lembra se o usuário deixou a sidebar recolhida. */
const COLLAPSED_STORAGE_KEY = 'sidebarRecolhida'

/**
 * Monta as seções do menu lateral de acordo com o perfil do usuário.
 * - Todos: Chamados, Novo chamado e Meu perfil.
 * - Técnicos e administradores: também Triagem, Dashboard e a seção Cadastros.
 * - Administradores: também Usuários e Auditoria, no início da seção Conta.
 * @param {object} user Usuário logado.
 * @returns {{ title: string, items: { to: string, label: string, Icon: Function, end?: boolean }[] }[]}
 */
function menuSectionsFor(user) {
  const sections = [{
    title: 'Atendimento',
    items: [
      // `end: true` faz o link só ficar ativo na rota exata, e não em /chamados/novo.
      { to: '/chamados', label: 'Chamados', Icon: IconTicket, end: true },
      { to: '/chamados/novo', label: 'Novo chamado', Icon: IconPlus },
    ],
  }]
  if (isTechnician(user)) {
    sections[0].items.push({ to: '/triagem', label: 'Triagem', Icon: IconClock }, { to: '/dashboard', label: 'Dashboard', Icon: IconChart })
    sections.push({
      title: 'Cadastros',
      items: [
        { to: '/cadastros/setores', label: 'Setores', Icon: IconBuilding },
        { to: '/cadastros/categorias', label: 'Categorias', Icon: IconTag },
        { to: '/cadastros/equipamentos', label: 'Equipamentos', Icon: IconMonitor },
      ],
    })
  }
  const accountItems = [{ to: '/perfil', label: 'Meu perfil', Icon: IconUser }]
  if (isAdmin(user)) accountItems.unshift({ to: '/gestao/usuarios', label: 'Usuários', Icon: IconUsers }, { to: '/gestao/auditoria', label: 'Auditoria', Icon: IconShield })
  sections.push({ title: 'Conta', items: accountItems })
  return sections
}

/** Indica se a janela atual é estreita o bastante para usar a sidebar em modo gaveta. */
const isNarrowScreen = () => window.innerWidth <= DRAWER_BREAKPOINT_PX

/** Lê se o usuário deixou a sidebar recolhida na última visita (padrão: aberta). */
function readCollapsedPreference() {
  try {
    return localStorage.getItem(COLLAPSED_STORAGE_KEY) === '1'
  } catch {
    return false
  }
}

/**
 * Link do menu lateral. No item ativo, mostra um fundo e uma barra de destaque
 * que "deslizam" de um item para outro (animação compartilhada via `layoutId`).
 * Com a sidebar recolhida, mostra só o ícone e usa o rótulo como dica (title).
 * @param {{ to: string, label: string, Icon: Function, end?: boolean, iconsOnly: boolean }} props
 */
function SidebarLink({ to, label, Icon, end, iconsOnly }) {
  return (
    <NavLink to={to} end={end} title={iconsOnly ? label : undefined} aria-label={iconsOnly ? label : undefined}
      className={({ isActive }) => `sidebar-link${isActive ? ' active' : ''}`}>
      {({ isActive }) => (
        <>
          {/* Destaque do item ativo: fundo e barra lateral animados entre os links. */}
          {isActive && (
            <>
              <motion.span layoutId="sidebar-active-background" className="sidebar-ativo-bg" transition={snappySpring} />
              <motion.span layoutId="sidebar-active-bar" className="sidebar-ativo-barra" transition={snappySpring} />
            </>
          )}
          {/* Ícone que cresce levemente ao passar o mouse. */}
          <motion.span className="sidebar-link-icon" whileHover={{ scale: 1.15 }} transition={snappySpring}>
            <Icon />
          </motion.span>
          {/* Texto do link, com entrada e saída suaves ao expandir ou recolher a sidebar. */}
          <AnimatePresence initial={false}>
            {!iconsOnly && (
              <motion.span className="sidebar-link-label" initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -6 }} transition={{ duration: 0.16 }}>
                {label}
              </motion.span>
            )}
          </AnimatePresence>
        </>
      )}
    </NavLink>
  )
}

/**
 * Gerencia sidebar fixa (recolhível) em telas largas e gaveta em telas estreitas.
 * @returns {object} Estado da sidebar e funções de controle usados pelo Layout.
 */
function useSidebarState() {
  const { pathname } = useLocation()
  const [narrowScreen, setNarrowScreen] = useState(isNarrowScreen)
  const [collapsed, setCollapsed] = useState(readCollapsedPreference)
  const [drawerOpen, setDrawerOpen] = useState(false)

  // Acompanha o redimensionamento da janela para alternar entre sidebar fixa e gaveta.
  useEffect(() => {
    const updateScreenSize = () => setNarrowScreen(isNarrowScreen())
    window.addEventListener('resize', updateScreenSize)
    return () => window.removeEventListener('resize', updateScreenSize)
  }, [])

  // Fecha a gaveta ao navegar para outra página ou ao mudar o tipo de tela.
  useEffect(() => setDrawerOpen(false), [pathname, narrowScreen])

  // Gaveta aberta: Esc fecha e a página de trás não rola.
  useEffect(() => {
    if (!drawerOpen) return undefined
    const closeOnEscape = (event) => event.key === 'Escape' && setDrawerOpen(false)
    document.addEventListener('keydown', closeOnEscape)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', closeOnEscape)
      document.body.style.overflow = ''
    }
  }, [drawerOpen])

  // Marca o <html> com a classe `sidebar-gaveta` em telas estreitas, para o CSS ajustar o layout.
  useEffect(() => {
    document.documentElement.classList.toggle('sidebar-gaveta', narrowScreen)
    return () => document.documentElement.classList.remove('sidebar-gaveta')
  }, [narrowScreen])

  /**
   * Ação do botão de menu: em tela estreita abre/fecha a gaveta; em tela larga
   * recolhe/expande a sidebar e salva essa preferência.
   */
  const toggleSidebar = () => {
    if (narrowScreen) {
      setDrawerOpen((open) => !open)
      return
    }
    const nextCollapsed = !collapsed
    try {
      localStorage.setItem(COLLAPSED_STORAGE_KEY, nextCollapsed ? '1' : '0')
    } catch {
      /* preferência vale só nesta visita */
    }
    setCollapsed(nextCollapsed)
  }

  // Valores derivados do estado:
  // - iconsOnly: sidebar recolhida (só existe em tela larga).
  // - toggleLabel: texto acessível do botão de menu, conforme a ação que ele fará.
  // - sidebarAnimation: posição e largura animadas. Em tela estreita, a gaveta fechada
  //   é deslocada para fora da tela pela esquerda (largura + 24px de margem para a sombra).
  const iconsOnly = collapsed && !narrowScreen
  const toggleLabel = narrowScreen
    ? (drawerOpen ? 'Fechar menu' : 'Abrir menu')
    : (collapsed ? 'Expandir menu' : 'Recolher menu')
  const sidebarAnimation = narrowScreen
    ? { x: drawerOpen ? 0 : -(SIDEBAR_WIDTH.expanded + 24), width: SIDEBAR_WIDTH.expanded }
    : { x: 0, width: iconsOnly ? SIDEBAR_WIDTH.collapsed : SIDEBAR_WIDTH.expanded }

  return {
    narrowScreen, drawerOpen, iconsOnly, toggleLabel, sidebarAnimation, toggleSidebar,
    sidebarHidden: narrowScreen && !drawerOpen,
    expanded: narrowScreen ? drawerOpen : !collapsed,
    closeDrawer: () => setDrawerOpen(false),
  }
}

/* ---- Ação principal da página, exibida na navbar ---- */

/**
 * Contexto que guarda o elemento da navbar onde cada página pode colocar sua ação
 * principal (por exemplo, o botão "Novo chamado").
 */
const NavbarActionSlotContext = createContext(null)

/**
 * Renderiza o conteúdo recebido dentro da navbar, mesmo sendo declarado dentro da página.
 * Usa um portal do React, que "teletransporta" o elemento para outro ponto do DOM.
 * Fora do Layout (sem espaço disponível), não mostra nada.
 * @param {{ children: React.ReactNode }} props
 */
export function NavbarAction({ children }) {
  const slot = useContext(NavbarActionSlotContext)
  if (!slot) return null
  return createPortal(
    <motion.div className="navbar-acao" initial={{ opacity: 0, y: -14, scale: 0.94 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={softSpring}>
      {children}
    </motion.div>,
    slot,
  )
}

/** Logotipo do Chamar com nome e subtítulo, usado na navbar e nas páginas públicas. */
export function BrandLockup() {
  return (
    <span className="brand-lockup">
      <ChamarMark size={34} />
      <span>
        <strong>Chamar</strong>
        <small>Central de chamados de TI</small>
      </span>
    </span>
  )
}

/**
 * Layout da área logada. A página da rota atual é obtida por `useOutlet()` e
 * exibida dentro da área de conteúdo, com animação de entrada e saída.
 */
export function Layout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const outlet = useOutlet()
  // Elemento da navbar que recebe a ação da página. É guardado em estado (via ref de
  // função) para que as páginas sejam renderizadas de novo quando ele ficar disponível.
  const [navbarActionSlot, setNavbarActionSlot] = useState(null)
  const sidebarRef = useRef(null)
  const sidebar = useSidebarState()

  // Gaveta fechada: links fora da tela não recebem foco pelo Tab.
  useEffect(() => {
    sidebarRef.current?.toggleAttribute('inert', sidebar.sidebarHidden)
  }, [sidebar.sidebarHidden])

  /** Encerra a sessão e leva o usuário ao login, sem deixar a página atual no histórico. */
  const signOut = async () => {
    await logout()
    navigate('/login', { replace: true })
  }

  return (
    <div className="app-layout">
      {/* Barra superior: botão de menu, logotipo, ação da página atual e troca de tema. */}
      <nav className="navbar" aria-label="Barra superior">
        <button type="button" className="navbar-btn" onClick={sidebar.toggleSidebar} aria-label={sidebar.toggleLabel}
          title={sidebar.toggleLabel} aria-expanded={sidebar.expanded} aria-controls="app-sidebar">
          <IconMenu width={20} height={20} />
        </button>
        <NavLink to="/chamados" className="navbar-brand"><BrandLockup /></NavLink>
        <div className="navbar-acoes">
          {/* Espaço preenchido pelas páginas por meio do componente NavbarAction. */}
          <div ref={setNavbarActionSlot} className="navbar-slot" />
          <ThemeToggleButton />
        </div>
      </nav>

      <div className="app-shell">
        {/* Fundo escurecido atrás da gaveta (só em tela estreita); clicar nele fecha a gaveta. */}
        <AnimatePresence>
          {sidebar.narrowScreen && sidebar.drawerOpen && (
            <motion.div className="sidebar-overlay" onClick={sidebar.closeDrawer} aria-hidden="true"
              initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }} />
          )}
        </AnimatePresence>

        {/* Menu lateral: largura e posição animadas conforme o estado (fixa, recolhida ou gaveta). */}
        <motion.aside id="app-sidebar" ref={sidebarRef} className="sidebar" aria-label="Menu principal"
          initial={false} animate={sidebar.sidebarAnimation} transition={softSpring}>
          {/* Seções e links do menu, conforme o perfil do usuário. */}
          <div className="sidebar-scroll">
            {menuSectionsFor(user).map((section) => (
              <div key={section.title}>
                <div className="sidebar-section">{sidebar.iconsOnly ? '' : section.title}</div>
                <nav className="sidebar-nav">
                  {section.items.map((item) => <SidebarLink key={item.to} {...item} iconsOnly={sidebar.iconsOnly} />)}
                </nav>
              </div>
            ))}
          </div>
          {/* Rodapé da sidebar: avatar com iniciais, nome, perfil e botão de sair. */}
          <div className={`sidebar-footer${sidebar.iconsOnly ? ' is-compacto' : ''}`}>
            <span className="avatar" title={sidebar.iconsOnly ? user.name : undefined}>{initials(user.name)}</span>
            {!sidebar.iconsOnly && (
              <span className="sidebar-user">
                <span className="sidebar-user-name">{user.name}</span>
                <span className="sidebar-user-role">{roleLabel(user.role)}</span>
              </span>
            )}
            <button type="button" className="icon-btn" onClick={signOut} title="Sair" aria-label="Sair"><IconLogout width={16} height={16} /></button>
          </div>
        </motion.aside>

        {/* Área principal: página atual e rodapé. */}
        <div className="app-main">
          <main className="app-content">
            <NavbarActionSlotContext.Provider value={navbarActionSlot}>
              {/* mode="wait": a página antiga termina de sair antes de a nova entrar.
                  A chave pelo caminho da URL faz a animação rodar a cada troca de página. */}
              <AnimatePresence mode="wait" initial={false}>
                <motion.div key={location.pathname} className="page-transition" {...pageTransition}>{outlet}</motion.div>
              </AnimatePresence>
            </NavbarActionSlotContext.Provider>
          </main>
          <footer className="app-footer">© {new Date().getFullYear()} Chamar · Projeto acadêmico (TCC)</footer>
        </div>
      </div>
    </div>
  )
}
