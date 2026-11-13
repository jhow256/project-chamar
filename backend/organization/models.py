"""Modelos de cadastro da organização: setores e tipos de equipamento.

São catálogos simples usados para classificar usuários e chamados.
"""

from django.db import models


class NamedActiveCatalog(models.Model):
    """Base abstrata para catálogos com nome único e indicador de ativo.

    Não cria tabela própria: apenas fornece campos comuns aos modelos
    filhos. Em vez de excluir um item em uso, ele é desativado (active=False),
    preservando os chamados que já o referenciam.
    """

    name = models.CharField("nome", max_length=120, unique=True)
    active = models.BooleanField("ativo", default=True)
    created_at = models.DateTimeField("criado em", auto_now_add=True)

    class Meta:
        """Classe abstrata (sem tabela) com ordenação alfabética padrão."""

        abstract = True
        ordering = ["name"]

    def __str__(self):
        """Representa o item pelo nome."""
        return self.name


class Sector(NamedActiveCatalog):
    """Setor da organização ao qual usuários e chamados pertencem."""

    class Meta(NamedActiveCatalog.Meta):
        """Herda a ordenação da base e define os nomes exibidos no admin."""

        verbose_name = "setor"
        verbose_name_plural = "setores"


class EquipmentType(NamedActiveCatalog):
    """Tipo de equipamento relacionado ao chamado (ex.: computador, impressora)."""

    class Meta(NamedActiveCatalog.Meta):
        """Herda a ordenação da base e define os nomes exibidos no admin."""

        verbose_name = "tipo de equipamento"
        verbose_name_plural = "tipos de equipamento"
