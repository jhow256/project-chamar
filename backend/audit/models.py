"""Modelo da trilha de auditoria.

Cada registro descreve uma ação relevante (login, alteração de usuário,
mudança de status de chamado, exportação de dados etc.), quem a executou,
sobre qual recurso e a partir de qual IP (guardado apenas como hash, em
conformidade com a LGPD).
"""

from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """Registro imutável de uma ação executada no sistema.

    Depois de criado, o registro não pode ser alterado nem excluído pelo ORM,
    o que garante que a trilha de auditoria não seja adulterada.
    """

    # SET_NULL mantém o log mesmo que o usuário seja removido; ações anônimas
    # (por exemplo, login com falha) ficam sem usuário.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_logs")
    # Código da ação, por exemplo "LOGIN" ou "TICKET_STATUS_CHANGED".
    action = models.CharField("ação", max_length=80)
    # Identificador do recurso afetado, no formato "tipo:id" (ex.: "user:<uuid>").
    resource = models.CharField("recurso", max_length=120)
    # Hash SHA-256 com salt do IP; o IP em texto claro nunca é gravado.
    ip_hash = models.CharField("hash do IP", max_length=64, blank=True)
    # Informações complementares da ação (nunca senhas ou dados sensíveis).
    details = models.JSONField("detalhes", default=dict, blank=True)
    created_at = models.DateTimeField("criado em", auto_now_add=True)

    def save(self, *args, **kwargs):
        """Permite apenas a inserção; um registro já salvo (com pk) não pode ser alterado."""
        if self.pk:
            raise ValueError("O log de auditoria é imutável.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """Impede a exclusão individual de registros de auditoria."""
        raise ValueError("O log de auditoria é imutável.")

    class Meta:
        """Ordena do mais recente para o mais antigo e indexa consultas por usuário e data."""

        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "created_at"])]
