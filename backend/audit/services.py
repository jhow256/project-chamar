"""Funções auxiliares para registrar eventos na trilha de auditoria.

As views chamam `audit(...)` sempre que executam uma ação relevante. O IP do
cliente é pseudonimizado com hash e salt antes de ser gravado (LGPD).
"""

import hashlib
from django.conf import settings
from .models import AuditLog


def client_ip(request):
    """Descobre o IP real do cliente que fez a requisição.

    Atrás de um proxy reverso (Nginx), o REMOTE_ADDR é o IP do proxy e o IP
    original chega no cabeçalho X-Forwarded-For. Esse cabeçalho só é usado
    quando TRUST_X_FORWARDED_FOR está ativo, pois sem um proxy confiável o
    próprio cliente poderia forjá-lo para escapar do bloqueio de login.
    """
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if settings.TRUST_X_FORWARDED_FOR and forwarded:
        # O primeiro IP da lista é o do cliente original.
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def audit(request, action, resource, details=None, user=None):
    """Grava um registro de auditoria para a requisição atual.

    Parâmetros:
    - action: código da ação executada (ex.: "LOGIN");
    - resource: recurso afetado, no formato "tipo:id";
    - details: dicionário opcional com informações complementares;
    - user: autor da ação quando ele ainda não está na requisição (por
      exemplo, no próprio login ou na redefinição de senha).
    """
    raw_ip = client_ip(request)
    # Pseudonimização do IP: permite correlacionar eventos do mesmo IP sem guardá-lo.
    ip_hash = hashlib.sha256(f"{settings.AUDIT_IP_SALT}:{raw_ip}".encode()).hexdigest() if raw_ip else ""
    # Requisições anônimas (ex.: login com falha) são registradas sem usuário.
    if user is None and getattr(request, "user", None) and request.user.is_authenticated:
        user = request.user
    return AuditLog.objects.create(user=user, action=action, resource=resource, ip_hash=ip_hash, details=details or {})
