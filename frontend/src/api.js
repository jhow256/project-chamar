/**
 * Camada de comunicação com a API (backend Django).
 *
 * Reúne o cliente HTTP configurado (axios), o controle do token de acesso,
 * a renovação automática da sessão, utilitários de listagem, tratamento de
 * erros, envio de anexos e dois hooks React usados pelas páginas para
 * carregar dados (useResource) e executar ações (useAction).
 */
import axios from 'axios'
import { useCallback, useEffect, useRef, useState } from 'react'

// Configurações gerais da API.
// - API_BASE_URL: endereço base; vem da variável de ambiente VITE_API_URL ou usa '/api/v1'
//   (mesma origem, servida pelo Nginx). A barra final é removida para evitar "//" nas URLs.
// - MAX_PAGE_SIZE: maior quantidade de itens pedida por página.
// - MAX_ATTACHMENT_BYTES / ALLOWED_ATTACHMENT_TYPES: limites de anexos (5 MB; PNG, JPG ou PDF),
//   checados no navegador antes do envio para dar retorno imediato ao usuário.
// - SESSION_ENDPOINTS: rotas de sessão que nunca devem disparar a renovação automática do token.
// - credentialOptions: envia os cookies (sessão e CSRF) e repassa o token CSRF no cabeçalho
//   esperado pelo Django.
const API_BASE_URL = (import.meta.env.VITE_API_URL || '/api/v1').replace(/\/$/, '')
const MAX_PAGE_SIZE = 100
const MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024
const ALLOWED_ATTACHMENT_TYPES = ['image/png', 'image/jpeg', 'application/pdf']
const SESSION_ENDPOINTS = /\/auth\/(login|refresh|logout)\/$/
const credentialOptions = { withCredentials: true, xsrfCookieName: 'csrftoken', xsrfHeaderName: 'X-CSRFToken' }

/** Nome do evento global disparado quando a sessão expira e não pode ser renovada. */
export const SESSION_EXPIRED_EVENT = 'chamar:session-expired'

/**
 * O token de acesso fica só em memória (não em localStorage), o que reduz o risco
 * de roubo por scripts maliciosos; a sessão é renovada pelo cookie HttpOnly.
 * `pendingRefresh` guarda a renovação em andamento para que ela não seja repetida.
 */
let accessToken = ''
let pendingRefresh = null

/**
 * Atualiza o token de acesso usado nas próximas requisições.
 * @param {string} token Novo token JWT; valor vazio encerra o uso do token.
 */
export function setAccessToken(token) {
  accessToken = token || ''
}

/** Cliente HTTP principal da aplicação, já apontado para a API e com envio de cookies. */
export const api = axios.create({ baseURL: API_BASE_URL, ...credentialOptions })

// Antes de cada requisição, anexa o token de acesso no cabeçalho Authorization.
api.interceptors.request.use((config) => {
  if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`
  return config
})

/**
 * Renova o token de acesso usando o cookie de renovação. Chamadas simultâneas
 * compartilham a mesma requisição, evitando várias renovações ao mesmo tempo.
 * @returns {Promise<string>} O novo token de acesso.
 */
export function refreshAccessToken() {
  pendingRefresh ??= axios
    .post(`${API_BASE_URL}/auth/refresh/`, null, credentialOptions)
    .then(({ data }) => {
      setAccessToken(data.access)
      return data.access
    })
    .finally(() => {
      pendingRefresh = null
    })
  return pendingRefresh
}

// Quando a API responde 401 (token expirado), tenta renovar o token uma única vez
// e repete a requisição original. Se a renovação falhar, limpa o token e avisa o
// restante da aplicação (evento SESSION_EXPIRED_EVENT) para levar o usuário ao login.
api.interceptors.response.use(undefined, async (error) => {
  const request = error.config
  const shouldRefresh =
    error.response?.status === 401 && request && !request.sessionRetried && !SESSION_ENDPOINTS.test(request.url)
  if (!shouldRefresh) throw error

  request.sessionRetried = true
  try {
    await refreshAccessToken()
  } catch {
    setAccessToken('')
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
    throw error
  }
  return api(request)
})

/**
 * Extrai a lista de itens de uma resposta, seja ela uma lista simples ou paginada ({ results }).
 * @param {Array|object} data Corpo da resposta da API.
 * @returns {Array} Itens da resposta (lista vazia se não houver).
 */
export const rowsOf = (data) => (Array.isArray(data) ? data : data?.results ?? [])

/**
 * Busca a primeira página de uma listagem, já com o tamanho máximo de página.
 * @param {string} path Rota da API.
 * @param {object} [params] Filtros adicionais enviados na URL.
 * @returns {Promise<Array>} Itens retornados.
 */
export const fetchList = (path, params) =>
  api.get(path, { params: { page_size: MAX_PAGE_SIZE, ...params } }).then(({ data }) => rowsOf(data))

/**
 * Busca um cadastro (setores, categorias etc.) e mantém apenas os itens ativos,
 * usados para preencher as opções dos formulários.
 * @param {string} path Rota do cadastro na API.
 */
export const fetchActiveCatalog = (path) => fetchList(path).then((items) => items.filter((item) => item.active))

/**
 * Percorre todas as páginas de uma listagem paginada e junta os resultados.
 * O laço termina quando a API indica que não há próxima página (`next` vazio).
 * @param {string} path Rota da API.
 * @param {object} [params] Filtros adicionais.
 * @returns {Promise<Array>} Todos os itens de todas as páginas.
 */
export async function fetchAllPages(path, params) {
  const rows = []
  for (let page = 1; ; page += 1) {
    const { data } = await api.get(path, { params: { ...params, page, page_size: MAX_PAGE_SIZE } })
    rows.push(...rowsOf(data))
    if (!data.next) return rows
  }
}

/**
 * Procura, de forma recursiva, o primeiro texto dentro de um valor qualquer
 * (texto, lista ou objeto). Serve para achar a primeira mensagem de erro de validação.
 * @param {*} value Valor a inspecionar.
 * @returns {string|undefined} Primeiro texto encontrado.
 */
function firstText(value) {
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.map(firstText).find(Boolean)
  if (value && typeof value === 'object') return Object.values(value).map(firstText).find(Boolean)
  return undefined
}

/**
 * Gera uma mensagem legível a partir do padrão de erro da API ({ erro: { mensagem, detalhes } }).
 * Prioriza o detalhe de validação; depois a mensagem geral; por fim, um texto padrão.
 * Sem resposta do servidor, informa problema de conexão.
 * @param {Error} error Erro lançado pelo axios.
 * @returns {string} Mensagem para exibir ao usuário.
 */
export function errorMessage(error) {
  if (!error?.response) return 'Não foi possível conectar ao servidor. Verifique sua conexão.'
  const apiError = error.response.data?.erro
  return firstText(apiError?.detalhes) || apiError?.mensagem || 'Não foi possível concluir a operação. Tente novamente.'
}

/**
 * Faz o navegador baixar um conteúdo como arquivo (por exemplo, um relatório CSV).
 * Cria um link temporário apontando para o conteúdo, clica nele e libera a memória.
 * @param {BlobPart} content Conteúdo do arquivo.
 * @param {string} fileName Nome sugerido para o arquivo.
 * @param {string} [type] Tipo MIME do arquivo.
 */
export function downloadFile(content, fileName, type = 'application/octet-stream') {
  const url = URL.createObjectURL(new Blob([content], { type }))
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  link.click()
  URL.revokeObjectURL(url)
}

/**
 * Verifica se algum anexo escolhido ultrapassa o tamanho ou tem tipo não permitido.
 * @param {File[]} files Arquivos selecionados.
 * @returns {string} Mensagem do primeiro problema encontrado, ou texto vazio se todos forem válidos.
 */
export function findAttachmentProblem(files) {
  const invalidFile = files.find((file) => file.size > MAX_ATTACHMENT_BYTES || !ALLOWED_ATTACHMENT_TYPES.includes(file.type))
  return invalidFile ? `${invalidFile.name}: envie PNG, JPG ou PDF com até 5 MB.` : ''
}

/**
 * Envia os anexos de um chamado, um por vez, como formulário multipart.
 * @param {number|string} ticketId Identificador do chamado.
 * @param {File[]} files Arquivos a enviar.
 */
export async function uploadAttachments(ticketId, files) {
  for (const file of files) {
    const body = new FormData()
    body.append('file', file)
    await api.post(`/tickets/${ticketId}/attachments/`, body)
  }
}

/**
 * Hook que carrega dados ao montar o componente e sempre que as dependências mudarem.
 * Mantém os dados anteriores durante a recarga, para a tela não "piscar".
 * @param {() => Promise<*>} load Função que busca os dados.
 * @param {Array} dependencies Valores que, ao mudar, disparam nova carga.
 * @returns {{ data: *, loading: boolean, error: string, reload: () => Promise<void> }}
 */
export function useResource(load, dependencies) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  // Número da requisição mais recente. Respostas de requisições antigas que chegarem
  // depois são ignoradas, evitando que dados desatualizados sobrescrevam os novos.
  const latestRequestId = useRef(0)

  // Executa a carga e atualiza os estados apenas se esta ainda for a requisição mais recente.
  const reload = useCallback(async () => {
    const requestId = ++latestRequestId.current
    const isLatest = () => requestId === latestRequestId.current
    setLoading(true)
    setError('')
    try {
      const result = await load()
      if (isLatest()) setData(result)
    } catch (loadError) {
      if (isLatest()) setError(errorMessage(loadError))
    } finally {
      if (isLatest()) setLoading(false)
    }
  }, dependencies)

  // Recarrega sempre que a função `reload` muda, ou seja, quando as dependências mudam.
  useEffect(() => {
    reload()
  }, [reload])

  return { data, loading, error, reload }
}

/**
 * Hook que executa uma ação do usuário (salvar, excluir etc.) controlando o estado
 * de carregamento, a mensagem de sucesso e a mensagem de erro.
 * @param {string} [initialNotice] Mensagem de sucesso exibida inicialmente.
 * @returns {{ busy: boolean, notice: string, error: string, run: Function, setError: Function }}
 *   `run(task, successMessage)` retorna true se a ação deu certo.
 */
export function useAction(initialNotice = '') {
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState(initialNotice)
  const [error, setError] = useState('')

  // Limpa as mensagens, executa a tarefa e registra o resultado (sucesso ou erro).
  const run = useCallback(async (task, successMessage = '') => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await task()
      setNotice(successMessage)
      return true
    } catch (taskError) {
      setError(errorMessage(taskError))
      return false
    } finally {
      setBusy(false)
    }
  }, [])

  return { busy, notice, error, run, setError }
}
