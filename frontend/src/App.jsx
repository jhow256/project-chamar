/**
 * Definição das rotas (URLs) da aplicação e das regras de acesso a cada uma.
 */
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { useAuth } from './auth'
import { isAdmin, isTechnician } from './format'
import { PageSkeleton } from './components/common'
import { Layout } from './components/Layout'
import { ErrorPage, LoginPage, PasswordResetConfirmPage, PasswordResetPage, PrivacyPage } from './pages/PublicPages'
import { NewTicketPage, TicketDetailPage, TicketListPage } from './pages/TicketPages'
import { CatalogPage, DashboardPage, ProfilePage, UsersPage } from './pages/ManagementPages'
import { AuditLogPage, TriagePage } from './pages/OperationsPages'

/**
 * Libera a rota apenas para usuários autenticados que atendem à regra de acesso.
 * - Enquanto a sessão é verificada, mostra um esqueleto de carregamento.
 * - Sem usuário, redireciona ao login guardando a página de origem (para voltar depois).
 * - Sem permissão, mostra a página de acesso não autorizado.
 * - Caso contrário, renderiza as rotas filhas (<Outlet />).
 * @param {{ canAccess?: (user: object) => boolean }} props Regra de acesso; por padrão, qualquer usuário logado.
 */
function ProtectedRoute({ canAccess = () => true }) {
  const { user, checkingSession } = useAuth()
  const location = useLocation()
  if (checkingSession) return <PageSkeleton />
  if (!user) return <Navigate to="/login" state={{ from: location }} replace />
  if (!canAccess(user)) return <ErrorPage title="Acesso não autorizado" description="Seu perfil não possui permissão para acessar esta área." />
  return <Outlet />
}

/** Componente raiz de rotas. As rotas aninhadas herdam a proteção e o layout das rotas acima delas. */
export default function App() {
  return (
    <Routes>
      {/* Páginas públicas: não exigem login nem usam o layout com menu. */}
      <Route path="/login" element={<LoginPage />} />
      <Route path="/recuperar-senha" element={<PasswordResetPage />} />
      <Route path="/redefinir-senha" element={<PasswordResetConfirmPage />} />
      <Route path="/privacidade" element={<PrivacyPage />} />

      {/* Área logada: qualquer usuário autenticado, dentro do layout com navbar e sidebar. */}
      <Route element={<ProtectedRoute />}>
        <Route element={<Layout />}>
          {/* A raiz "/" leva direto à lista de chamados. */}
          <Route index element={<Navigate to="/chamados" replace />} />
          <Route path="chamados" element={<TicketListPage />} />
          <Route path="chamados/novo" element={<NewTicketPage />} />
          <Route path="chamados/:id" element={<TicketDetailPage />} />
          <Route path="perfil" element={<ProfilePage />} />

          {/* Área técnica: painel e cadastros, para técnicos e administradores. */}
          <Route element={<ProtectedRoute canAccess={isTechnician} />}>
            <Route path="dashboard" element={<DashboardPage />} />
            <Route path="triagem" element={<TriagePage />} />
            <Route path="cadastros/setores" element={<CatalogPage catalog="sectors" />} />
            <Route path="cadastros/categorias" element={<CatalogPage catalog="categories" />} />
            <Route path="cadastros/equipamentos" element={<CatalogPage catalog="equipmentTypes" />} />
          </Route>

          {/* Área administrativa: usuários e auditoria, só para administradores. Fica em /gestao/ porque
              /admin/ é do painel do Django (o Nginx encaminha esse prefixo ao backend). */}
          <Route element={<ProtectedRoute canAccess={isAdmin} />}>
            <Route path="gestao/usuarios" element={<UsersPage />} />
            <Route path="gestao/auditoria" element={<AuditLogPage />} />
          </Route>

          {/* Qualquer outro endereço: página "não encontrada". */}
          <Route path="*" element={<ErrorPage />} />
        </Route>
      </Route>
    </Routes>
  )
}
