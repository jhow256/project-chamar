"""Permissões de acesso baseadas no perfil (role) do usuário.

São usadas nas views para restringir endpoints a técnicos ou administradores.
Superusuários sempre têm acesso.
"""

from rest_framework.permissions import BasePermission


class IsTechnician(BasePermission):
    """Permite acesso a técnicos e administradores (perfis que atendem chamados)."""

    message = "Acesso permitido somente para técnicos e administradores."

    def has_permission(self, request, view):
        """Retorna True se o usuário estiver logado e tiver perfil TECNICO ou ADMIN."""
        user = request.user
        return bool(
            user.is_authenticated
            and (user.is_superuser or user.role in ("TECNICO", "ADMIN"))
        )


class IsAdmin(BasePermission):
    """Permite acesso apenas a administradores."""

    message = "Acesso permitido somente para administradores."

    def has_permission(self, request, view):
        """Retorna True se o usuário estiver logado e tiver perfil ADMIN."""
        user = request.user
        return bool(user.is_authenticated and (user.is_superuser or user.role == "ADMIN"))
