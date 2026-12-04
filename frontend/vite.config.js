/**
 * Configuração do Vite, ferramenta que roda o servidor de desenvolvimento
 * e gera os arquivos finais (build) do frontend.
 */
import process from 'node:process'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Em desenvolvimento (npm run dev), as chamadas à API passam pelo Nginx do Docker,
// mantendo a mesma origem usada em produção. Sem Docker, a variável
// VITE_PROXY_TARGET aponta o proxy direto para o Django (ex.: http://127.0.0.1:8000).
// `changeOrigin: false` preserva o cabeçalho Host original da requisição.
const nginxProxy = { target: process.env.VITE_PROXY_TARGET || 'http://localhost', changeOrigin: false }

// - plugins: suporte a React (JSX e recarga rápida durante o desenvolvimento).
// - server.proxy: encaminha ao Nginx as rotas da API, do painel admin do Django e dos arquivos estáticos.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': nginxProxy, '/admin': nginxProxy, '/static': nginxProxy } },
})
