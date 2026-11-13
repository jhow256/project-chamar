/**
 * Autenticação do usuário no frontend.
 *
 * Disponibiliza, por meio de um contexto React, o usuário logado e as funções
 * de login, logout e recarga dos dados do usuário para toda a aplicação.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { SESSION_EXPIRED_EVENT, api, refreshAccessToken, setAccessToken } from './api'

/** Contexto que guarda o estado de autenticação compartilhado entre os componentes. */
const AuthContext = createContext(null)

/**
 * Provedor de autenticação. Deve envolver a aplicação para que qualquer componente
 * possa usar `useAuth()`.
 * @param {{ children: React.ReactNode }} props
 */
export function AuthProvider({ children }) {
  // `user`: dados do usuário logado (null quando não há sessão).
  // `checkingSession`: true enquanto o app verifica se existe uma sessão ativa ao abrir.
  const [user, setUser] = useState(null)
  const [checkingSession, setCheckingSession] = useState(true)

  /** Busca na API os dados atualizados do usuário logado. */
  const reloadUser = useCallback(async () => {
    const { data } = await api.get('/auth/me/')
    setUser(data)
    return data
  }, [])

  /** Encerra a sessão apenas no navegador: apaga o token e o usuário da memória. */
  const endSession = useCallback(() => {
    setAccessToken('')
    setUser(null)
  }, [])

  // Ao abrir o app, tenta retomar a sessão pelo cookie de renovação.
  // Também passa a escutar o evento de sessão expirada (disparado em api.js)
  // e remove essa escuta quando o provedor é desmontado.
  useEffect(() => {
    refreshAccessToken()
      .then(reloadUser)
      .catch(endSession)
      .finally(() => setCheckingSession(false))
    window.addEventListener(SESSION_EXPIRED_EVENT, endSession)
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, endSession)
  }, [])

  /**
   * Faz login com e-mail e senha. Em caso de sucesso, guarda o token e o usuário.
   * @param {string} email
   * @param {string} password
   * @returns {Promise<object>} Dados do usuário autenticado.
   */
  const login = useCallback(async (email, password) => {
    const { data } = await api.post('/auth/login/', { email, password })
    setAccessToken(data.access)
    setUser(data.user)
    return data.user
  }, [])

  /** Faz logout no servidor e, mesmo que a chamada falhe, encerra a sessão local. */
  const logout = useCallback(async () => {
    try {
      await api.post('/auth/logout/')
    } finally {
      endSession()
    }
  }, [])

  // O valor do contexto é memorizado para não forçar nova renderização dos
  // consumidores quando nada relevante mudou.
  const value = useMemo(
    () => ({ user, checkingSession, login, logout, reloadUser }),
    [user, checkingSession, login, logout, reloadUser],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

/**
 * Hook de acesso ao contexto de autenticação.
 * @returns {{ user: object|null, checkingSession: boolean, login: Function, logout: Function, reloadUser: Function }}
 */
export const useAuth = () => useContext(AuthContext)
