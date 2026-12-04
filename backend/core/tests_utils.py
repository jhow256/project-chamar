"""Funções auxiliares (fábricas) compartilhadas pelos testes automatizados.

Criam setores, categorias, usuários e chamados com valores padrão válidos,
para que cada teste informe apenas o que é relevante para a regra testada.
"""

import itertools
import logging

from django.utils import timezone

from accounts.models import User
from organization.models import EquipmentType, Sector
from tickets.models import Category, Ticket

# Contador global usado para gerar nomes e e-mails únicos entre os testes.
_seq = itertools.count(1)

# Senha forte usada nos testes que precisam de login real (>= 10 caracteres).
SENHA_PADRAO = "SenhaForte@2026!"


def make_sector(name=None, **kw):
    """Cria um setor ativo com nome único."""
    return Sector.objects.create(name=name or f"Setor {next(_seq)}", **kw)


def make_equipment_type(name=None, **kw):
    """Cria um tipo de equipamento ativo com nome único."""
    return EquipmentType.objects.create(name=name or f"Equipamento {next(_seq)}", **kw)


def make_category(name=None, **kw):
    """Cria uma categoria de chamado ativa com nome único."""
    return Category.objects.create(name=name or f"Categoria {next(_seq)}", **kw)


def make_user(role=User.Role.COLLABORATOR, sector=None, password=None, **kw):
    """Cria um usuário com o perfil informado.

    Sem `password`, a senha fica inutilizável (mais rápido, pois evita o hash
    Argon2); informe uma senha apenas nos testes que fazem login de verdade.
    Colaboradores recebem um setor automaticamente, pois precisam dele para
    abrir chamados.
    """
    n = next(_seq)
    if sector is None and role == User.Role.COLLABORATOR:
        sector = make_sector()
    kw.setdefault("email", f"usuario{n}@teste.local")
    kw.setdefault("name", f"Usuário {n}")
    return User.objects.create_user(password=password, role=role, sector=sector, **kw)


def make_ticket(requester, **kw):
    """Cria um chamado diretamente pelo ORM (sem passar pela API).

    O setor padrão é o do solicitante e a categoria é criada se não for
    informada. Para status RESOLVIDO/FECHADO a data de resolução é
    preenchida automaticamente, respeitando a restrição do banco.
    """
    kw.setdefault("title", "Computador não liga")
    kw.setdefault("description", "O computador da recepção não liga desde ontem.")
    kw.setdefault("sector", requester.sector or make_sector())
    if "category" not in kw:
        kw["category"] = make_category()
    if kw.get("status") in (Ticket.Status.RESOLVED, Ticket.Status.CLOSED):
        kw.setdefault("resolved_at", timezone.now())
        kw.setdefault("solution", "Problema resolvido.")
    return Ticket.objects.create(requester=requester, **kw)


# As respostas 4xx esperadas nos testes (403, 404, 409...) e as recusas de
# CSRF geram avisos nos loggers do Django. Eles são silenciados para deixar a
# saída dos testes limpa (erros de verdade continuam aparecendo).
logging.getLogger("django.request").setLevel(logging.ERROR)
logging.getLogger("django.security.csrf").setLevel(logging.ERROR)
