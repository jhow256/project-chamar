/**
 * Páginas públicas, acessíveis sem login: login, recuperação e redefinição de senha,
 * política de privacidade e a página de erro (endereço inexistente ou sem permissão).
 */
import { useRef, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { motion, useAnimationControls } from 'motion/react'
import { api, useAction } from '../api'
import { useAuth } from '../auth'
import { firstName } from '../format'
import { prefersReducedMotion, snappySpring } from '../motion'
import { ThemeToggleButton } from '../theme'
import { ActionFeedback, Alert, PasswordField, TextField } from '../components/common'
import { ChamarMark, IconArrowRight, IconCheck, IconClock, IconMail, IconShield, IconTicket } from '../components/icons'
import { BrandLockup } from '../components/Layout'

// Página inicial após o login e tempo em que a mensagem de boas-vindas fica na tela.
const HOME_PATH = '/chamados'
const CONFIRMATION_PAUSE_MS = 1100
/** Retorna uma Promise que termina após o tempo informado (usada para pausas na animação). */
const wait = (milliseconds) => new Promise((resolve) => window.setTimeout(resolve, milliseconds))

/** Destaques do sistema exibidos no painel lateral da tela de login. */
const LOGIN_FEATURES = [
  { Icon: IconTicket, label: 'Abertura rápida de chamados' },
  { Icon: IconClock, label: 'Atendimento acompanhado' },
  { Icon: IconShield, label: 'Dados protegidos (LGPD)' },
]

/** Painel de apresentação da tela de login: logotipo, título, descrição e destaques. */
function BrandPanel() {
  return (
    <aside className="login-brand">
      <BrandLockup />
      <div className="login-brand-body">
        <h1 className="login-headline">
          Suporte de TI
          <span className="accent">sem complicação.</span>
        </h1>
        <p className="login-tagline">Registre problemas, acompanhe cada etapa do atendimento e veja os indicadores da equipe em um só lugar.</p>
        <div className="feature-row">
          {LOGIN_FEATURES.map(({ Icon, label }) => (
            <div key={label} className="feature-card"><Icon width={20} height={20} /><span>{label}</span></div>
          ))}
        </div>
      </div>
      <p className="login-footnote">© {new Date().getFullYear()} Chamar · Projeto acadêmico (TCC)</p>
    </aside>
  )
}

/**
 * Conteúdo do cartão após o login: logotipo animado com sinal de confirmação,
 * saudação pelo primeiro nome e barra de progresso até abrir o sistema.
 * @param {{ userName: string }} props Nome completo do usuário autenticado.
 */
function LoginConfirmation({ userName }) {
  const greetingName = firstName(userName)
  return (
    <div className="login-card-inner login-confirmacao" role="status" aria-live="polite">
      {/* Logotipo aparece crescendo; o sinal de confirmação surge logo depois (atraso de 0,25 s). */}
      <div className="login-confirmacao-logo">
        <motion.span className="login-confirmacao-mark" initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={snappySpring}>
          <ChamarMark size={52} />
        </motion.span>
        <motion.span className="login-confirmacao-check" aria-hidden="true" initial={{ scale: 0, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }} transition={{ ...snappySpring, delay: 0.25 }}>
          <IconCheck width={16} height={16} strokeWidth={3} />
        </motion.span>
      </div>
      <h2 className="login-welcome">Bem-vindo{greetingName ? `, ${greetingName}` : ''}</h2>
      <p className="login-subtitle">Acesso confirmado. Abrindo o sistema…</p>
      <div className="login-progresso" aria-hidden="true"><span /></div>
    </div>
  )
}

/**
 * Página de login. Após autenticar, o cartão gira e mostra a confirmação antes
 * de levar o usuário à página que ele tentava acessar (ou à lista de chamados).
 * Em caso de erro, o cartão "balança" e a mensagem é exibida.
 */
export function LoginPage() {
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const cardAnimation = useAnimationControls()
  // Segura o redirecionamento automático enquanto o card gira.
  const signingInRef = useRef(false)
  const [credentials, setCredentials] = useState({ email: '', password: '' })
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [signedInUser, setSignedInUser] = useState(null)
  // Página de origem guardada pelo ProtectedRoute (App.jsx) ao redirecionar para o login.
  const destination = location.state?.from?.pathname || HOME_PATH

  // Usuário já logado (e fora da animação de entrada): vai direto para o destino.
  if (user && !signingInRef.current) return <Navigate to={destination} replace />

  /** Cria o tratador de digitação para um campo do formulário (e-mail ou senha). */
  const updateCredential = (field) => (event) => setCredentials({ ...credentials, [field]: event.target.value })

  /**
   * Meia-volta, troca o conteúdo com o card de lado e completa a volta.
   * Com redução de movimento ativada, apenas troca o conteúdo.
   * @param {() => void} swapContent Função que troca o conteúdo do cartão.
   */
  const flipCard = async (swapContent) => {
    if (prefersReducedMotion()) {
      swapContent()
      return
    }
    await cardAnimation.start({ rotateY: 90, scale: 0.96, transition: { duration: 0.35, ease: 'easeIn' } })
    swapContent()
    await cardAnimation.start({ rotateY: [-90, 0], scale: 1, transition: { duration: 0.5, ease: [0.22, 1, 0.36, 1] } })
  }

  /** Balança o cartão para os lados, sinalizando falha no login. */
  const shakeCard = () => cardAnimation.start({ x: [0, -10, 10, -6, 6, 0], transition: { duration: 0.4 } })

  /**
   * Envio do formulário: normaliza o e-mail (sem espaços e em minúsculas), faz login,
   * mostra a confirmação, espera um instante e navega para o destino.
   */
  const submitLogin = async (event) => {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    signingInRef.current = true
    try {
      const authenticatedUser = await login(credentials.email.trim().toLowerCase(), credentials.password)
      await flipCard(() => setSignedInUser(authenticatedUser))
      await wait(prefersReducedMotion() ? 600 : CONFIRMATION_PAUSE_MS)
      signingInRef.current = false
      navigate(destination, { replace: true })
    } catch (loginError) {
      signingInRef.current = false
      setError(loginError.response?.data?.erro?.mensagem || 'Não foi possível entrar. Tente novamente.')
      shakeCard()
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="login-split">
      <ThemeToggleButton className="login-tema" />
      {/* Lado esquerdo: apresentação do sistema. */}
      <BrandPanel />
      {/* Lado direito: cartão animado com o formulário ou a confirmação de acesso. */}
      <main className="login-form-side">
        <motion.div className="login-card" animate={cardAnimation} initial={false}>
          {signedInUser ? <LoginConfirmation userName={signedInUser.name} /> : (
            <form className="login-card-inner" onSubmit={submitLogin}>
              <h2 className="login-welcome">Bem-vindo</h2>
              <p className="login-subtitle">Faça login para acessar a central de chamados</p>
              <Alert>{error}</Alert>
              {/* Os valores de autoComplete ajudam o gerenciador de senhas do navegador. */}
              <TextField label="E-mail institucional" icon={IconMail} type="email" value={credentials.email}
                onChange={updateCredential('email')} required autoComplete="username" autoFocus placeholder="nome@chamar.local" />
              <PasswordField value={credentials.password} onChange={updateCredential('password')} required
                autoComplete="current-password" placeholder="••••••••" />
              <button className="btn primary block" type="submit" disabled={submitting}>
                {submitting ? 'Entrando…' : <><IconArrowRight width={16} height={16} /> ACESSAR SISTEMA</>}
              </button>
              {/* Links para recuperar senha e ler a política de privacidade. */}
              <div className="login-links">
                <Link to="/recuperar-senha">Esqueci minha senha</Link>
                <Link to="/privacidade">Política de privacidade</Link>
              </div>
            </form>
          )}
        </motion.div>
      </main>
    </div>
  )
}

/**
 * Página pública simples (fora da casca do app), com o botão de tema no canto.
 * @param {{ children: React.ReactNode }} props Conteúdo exibido no cartão central.
 */
function PublicPage({ children }) {
  return (
    <main className="public-page">
      <ThemeToggleButton className="login-tema" />
      <section className="public-card">{children}</section>
    </main>
  )
}

/**
 * Página de recuperação de senha. Envia o e-mail informado à API.
 * A mensagem de sucesso é a mesma exista ou não o cadastro, para não revelar
 * quais e-mails estão registrados no sistema.
 */
export function PasswordResetPage() {
  const [email, setEmail] = useState('')
  const resetRequest = useAction()

  /** Envia o pedido de recuperação com o e-mail normalizado. */
  const requestReset = (event) => {
    event.preventDefault()
    resetRequest.run(
      () => api.post('/auth/password-reset/', { email: email.trim().toLowerCase() }),
      'Se o e-mail estiver cadastrado, você receberá as instruções de recuperação.',
    )
  }

  return (
    <PublicPage>
      <h1>Recuperar senha</h1>
      <p>Informe seu e-mail institucional para receber as instruções.</p>
      <ActionFeedback action={resetRequest} />
      {/* Depois do envio bem-sucedido, o formulário some e fica só a mensagem. */}
      {!resetRequest.notice && (
        <form className="form-stack" onSubmit={requestReset}>
          <TextField label="E-mail" icon={IconMail} type="email" value={email} onChange={(event) => setEmail(event.target.value)} required autoFocus />
          <button className="btn primary block" disabled={resetRequest.busy}>{resetRequest.busy ? 'Enviando…' : 'Enviar instruções'}</button>
        </form>
      )}
      <Link className="back-link" to="/login">← Voltar para o login</Link>
    </PublicPage>
  )
}

/**
 * Página de redefinição de senha, aberta pelo link enviado por e-mail
 * (/redefinir-senha?uid=...&token=...). Envia o identificador, o token e a nova
 * senha à API, que confere o token e aplica as mesmas regras de força de senha
 * do cadastro. O token deixa de valer assim que a senha é trocada.
 */
export function PasswordResetConfirmPage() {
  const [searchParams] = useSearchParams()
  const userId = searchParams.get('uid') ?? ''
  const token = searchParams.get('token') ?? ''
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const resetConfirm = useAction()

  /** Confere se as duas senhas digitadas são iguais e envia a nova senha. */
  const confirmReset = (event) => {
    event.preventDefault()
    if (password !== confirmation) {
      resetConfirm.setError('As senhas digitadas não são iguais.')
      return
    }
    resetConfirm.run(
      () => api.post('/auth/password-reset/confirm/', { user_id: userId, token, new_password: password }),
      'Senha redefinida com sucesso. Você já pode entrar com a nova senha.',
    )
  }

  // Link incompleto (sem identificador ou token): orienta a pedir um novo.
  if (!userId || !token) {
    return (
      <PublicPage>
        <h1>Link inválido</h1>
        <p>O link de redefinição está incompleto ou expirou. Solicite um novo pela página de recuperação de senha.</p>
        <Link className="btn primary block" to="/recuperar-senha">Solicitar novo link</Link>
      </PublicPage>
    )
  }

  return (
    <PublicPage>
      <h1>Criar nova senha</h1>
      <p>Use pelo menos 10 caracteres, evitando senhas comuns ou parecidas com seus dados.</p>
      <ActionFeedback action={resetConfirm} />
      {resetConfirm.notice ? <Link className="btn primary block" to="/login">Ir para o login</Link> : (
        <form className="form-stack" onSubmit={confirmReset}>
          <PasswordField label="Nova senha" minLength={10} value={password} onChange={(event) => setPassword(event.target.value)} required autoFocus autoComplete="new-password" />
          <PasswordField label="Confirme a nova senha" minLength={10} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} required autoComplete="new-password" />
          <button className="btn primary block" disabled={resetConfirm.busy}>{resetConfirm.busy ? 'Salvando…' : 'Redefinir senha'}</button>
        </form>
      )}
      <Link className="back-link" to="/login">← Voltar para o login</Link>
    </PublicPage>
  )
}

/** Seções da política de privacidade (LGPD): pares [título, texto]. */
const PRIVACY_SECTIONS = [
  ['Dados tratados e finalidade', 'Tratamos nome, e-mail institucional, setor e registros dos chamados para identificar o solicitante, prestar suporte, manter a rastreabilidade e gerar indicadores agregados.'],
  ['Segurança e minimização', 'Adotamos controle de acesso por perfil, histórico de ações e proteção técnica. Não informe senhas, CPF, dados de saúde ou outros dados sensíveis em chamados, comentários e anexos.'],
  ['Compartilhamento e retenção', 'Os dados destinam-se à operação interna do suporte e não são compartilhados com terceiros. A retenção segue a política da organização e as obrigações legais.'],
  ['Seus direitos', 'Você pode acessar, corrigir e exportar seus dados pela página Meu perfil. Pedidos de anonimização são avaliados pelo administrador.'],
]

/** Página da política de privacidade, com as seções numeradas automaticamente. */
export function PrivacyPage() {
  return (
    <PublicPage>
      <h1>Política de Privacidade</h1>
      <p>Versão 1.0 · Como seus dados são utilizados na central de suporte.</p>
      {PRIVACY_SECTIONS.map(([title, text], index) => (
        <section key={title} className="privacy-section">
          <h2>{index + 1}. {title}</h2>
          <p>{text}</p>
        </section>
      ))}
      <Link className="back-link" to="/login">← Voltar</Link>
    </PublicPage>
  )
}

/**
 * Página de erro genérica. Por padrão indica "página não encontrada"; também é
 * usada pelo ProtectedRoute para "acesso não autorizado".
 * @param {{ title?: string, description?: string }} props
 */
export function ErrorPage({ title = 'Página não encontrada', description = 'O endereço informado não existe ou foi movido.' }) {
  return (
    <div className="error-page">
      <h1>{title}</h1>
      <p>{description}</p>
      <Link className="btn primary" to={HOME_PATH}>Ir para chamados</Link>
    </div>
  )
}
