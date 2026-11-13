"""Mapa de rotas (URLs) do projeto.

Todas as rotas da API ficam sob o prefixo /api/v1/ (versionamento). Os
recursos com CRUD completo são registrados em um router do DRF, que gera
automaticamente as rotas de listagem e detalhe; as demais rotas apontam
para views específicas.
"""

from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from accounts import views as account_views
from audit.views import AuditLogViewSet
from core.views import health
from organization.views import EquipmentTypeViewSet, SectorViewSet
from tickets.views import CategoryViewSet, TicketViewSet, download_attachment

# Router que gera as rotas dos ViewSets (ex.: /tickets/ e /tickets/<id>/).
router = DefaultRouter()
router.register("tickets", TicketViewSet, basename="ticket")
router.register("categories", CategoryViewSet)
router.register("sectors", SectorViewSet)
router.register("equipment-types", EquipmentTypeViewSet)
router.register("users", account_views.UserViewSet)
router.register("audit/logs", AuditLogViewSet)

urlpatterns = [
    # Painel administrativo nativo do Django.
    path("admin/", admin.site.urls),
    # Rotas geradas pelo router.
    path("api/v1/", include(router.urls)),
    # Autenticação: login, renovação do token, logout, recuperação de senha e perfil.
    path("api/v1/auth/login/", account_views.login),
    path("api/v1/auth/refresh/", account_views.refresh),
    path("api/v1/auth/logout/", account_views.logout),
    path("api/v1/auth/password-reset/", account_views.password_reset),
    path("api/v1/auth/password-reset/confirm/", account_views.password_reset_confirm),
    path("api/v1/auth/me/", account_views.me),
    path("api/v1/technicians/", account_views.technicians),
    # LGPD: exportação de dados pessoais, política de privacidade e consentimento.
    path("api/v1/me/data-export/", account_views.data_export),
    path("api/v1/privacy/policy/", account_views.privacy_policy),
    path("api/v1/privacy/consent/", account_views.consent),
    # Download de anexos com verificação de permissão (os arquivos não são públicos).
    path("api/v1/attachments/<int:pk>/download/", download_attachment),
    path("api/v1/dashboard/", include("dashboard.urls")),
    # Verificação de saúde usada pelo healthcheck do Docker.
    path("api/v1/health/", health),
    # Schema OpenAPI e interface Swagger para documentação interativa da API.
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]
