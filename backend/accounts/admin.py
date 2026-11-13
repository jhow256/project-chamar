"""Configuração do painel administrativo do Django (/admin) para o app accounts.

Registra os modelos de usuário, consentimento LGPD e tentativas de login,
definindo quais colunas aparecem nas listagens, quais campos podem ser
editados e ações em lote disponíveis para o administrador.
"""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import Consent, LoginAttempt, User


@admin.register(LoginAttempt)
class LoginAttemptAdmin(admin.ModelAdmin):
    """Tela de administração das tentativas de login por IP.

    Permite ao administrador consultar IPs (apenas o hash) com falhas
    acumuladas e desbloqueá-los manualmente antes do fim do prazo.
    Os campos de controle são somente leitura para evitar adulteração.
    """

    list_display = ["ip_hash", "failures", "blocked_until", "last_failure_at", "updated_at"]
    readonly_fields = ["ip_hash", "failures", "last_failure_at", "updated_at"]
    search_fields = ["ip_hash"]
    actions = ["desbloquear"]

    @admin.action(description="Desbloquear IPs selecionados")
    def desbloquear(self, request, queryset):
        """Ação em lote que zera as falhas e remove o bloqueio dos IPs selecionados."""
        updated = queryset.update(failures=0, blocked_until=None)
        self.message_user(request, f"{updated} registro(s) desbloqueado(s).")

@admin.register(User)
class CustomUserAdmin(UserAdmin):
    """Administração do usuário customizado, que usa e-mail no lugar de username.

    Reaproveita o UserAdmin padrão do Django, mas redefine os grupos de campos
    (fieldsets) para refletir os campos próprios do projeto: nome, perfil,
    setor e data de anonimização (LGPD).
    """

    # Ordena e pesquisa por e-mail, pois o modelo não possui o campo username.
    ordering = ["email"]
    list_display = ["email", "name", "role", "sector", "is_active", "is_staff", "is_superuser"]
    # Campos exibidos na tela de edição, agrupados em seções.
    fieldsets = ((None, {"fields": ("email", "password")}), ("Dados", {"fields": ("name", "role", "sector", "anonymized_at")}), ("Permissões", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}), ("Datas", {"fields": ("last_login", "date_joined")}))
    # Campos exibidos no formulário de criação de um novo usuário.
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("email", "name", "role", "sector", "password1", "password2")}),)
    search_fields = ["email", "name"]
# Registro simples (sem customização) dos aceites da política de privacidade.
admin.site.register(Consent)
