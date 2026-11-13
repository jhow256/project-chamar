/**
 * Ponto de entrada do frontend.
 *
 * Instala o efeito global de botões e monta a aplicação React dentro do
 * elemento #root do index.html, envolvida pelos provedores necessários.
 */
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { MotionConfig } from 'motion/react'
import { AuthProvider } from './auth'
import { ThemeProvider } from './theme'
import { ErrorBoundary } from './components/common'
import { installPressFeedback } from './motion'
import App from './App'
import './styles.css'

// Ativa uma única vez o efeito de "apertar" botões em toda a página.
installPressFeedback()

// Ordem dos provedores (de fora para dentro):
// - StrictMode: verificações extras do React em desenvolvimento.
// - ErrorBoundary: mostra uma tela amigável se algum componente falhar.
// - MotionConfig: respeita a preferência do sistema por menos animação.
// - ThemeProvider: tema claro/escuro.
// - BrowserRouter: navegação por URL; precisa vir antes do AuthProvider e do App,
//   que usam recursos de rota.
// - AuthProvider: usuário logado e funções de login/logout.
createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ErrorBoundary>
      <MotionConfig reducedMotion="user">
        <ThemeProvider>
          <BrowserRouter>
            <AuthProvider>
              <App />
            </AuthProvider>
          </BrowserRouter>
        </ThemeProvider>
      </MotionConfig>
    </ErrorBoundary>
  </StrictMode>,
)
