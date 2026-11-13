"""Modelos de dados do app accounts.

Define o usuário customizado do sistema (autenticado por e-mail e com perfil
de acesso), o registro de consentimentos à política de privacidade (LGPD) e
o controle de tentativas de login usado para bloquear IPs após falhas
consecutivas.
"""

import uuid

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UserManager(BaseUserManager):
    """Gerenciador responsável por criar usuários e superusuários.

    É necessário porque o modelo User não usa o campo username: a
    identificação é feita pelo e-mail.
    """

    # Permite que o gerenciador seja serializado nas migrations.
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        """Cria um usuário comum com e-mail normalizado e senha criptografada."""
        if not email:
            raise ValueError("O e-mail é obrigatório.")
        # O e-mail é salvo em minúsculas para evitar contas duplicadas que
        # diferem apenas por maiúsculas/minúsculas.
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        # set_password gera o hash da senha; o texto puro nunca é armazenado.
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password, **extra):
        """Cria um superusuário, garantindo que ele tenha o perfil ADMIN."""
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("role", User.Role.ADMIN)
        # Impede a criação de um superusuário inconsistente com as regras de perfil.
        if not extra["is_staff"] or not extra["is_superuser"]:
            raise ValueError("O superusuário deve ter is_staff e is_superuser ativos.")
        if extra["role"] != User.Role.ADMIN:
            raise ValueError("O superusuário deve possuir o perfil ADMIN.")
        return self.create_user(email, password, **extra)


class User(AbstractUser):
    """Usuário do sistema de chamados.

    Substitui o usuário padrão do Django (configurado em AUTH_USER_MODEL).
    Cada usuário possui um perfil (role) que determina o que ele pode fazer:
    colaboradores abrem chamados, técnicos atendem e administradores gerenciam
    o sistema. O usuário pode pertencer a um setor da organização.
    """

    class Role(models.TextChoices):
        """Perfis de acesso disponíveis. O primeiro valor é o gravado no banco."""

        COLLABORATOR = "COLABORADOR", "Colaborador"
        TECHNICIAN = "TECNICO", "Técnico"
        ADMIN = "ADMIN", "Administrador"

    # UUID como chave primária evita expor a quantidade de usuários e impede
    # que IDs sejam adivinhados sequencialmente nas URLs da API.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Remove o campo username herdado; o login é feito por e-mail.
    username = None
    email = models.EmailField("e-mail", unique=True)
    name = models.CharField("nome", max_length=150)
    role = models.CharField("perfil", max_length=12, choices=Role.choices, default=Role.COLLABORATOR)
    # PROTECT impede excluir um setor que ainda possui usuários vinculados.
    sector = models.ForeignKey("organization.Sector", on_delete=models.PROTECT, null=True, blank=True, related_name="users")
    # Preenchido quando os dados pessoais do usuário são anonimizados (LGPD).
    anonymized_at = models.DateTimeField("anonimizado em", null=True, blank=True)
    created_at = models.DateTimeField("criado em", auto_now_add=True)
    # Define o e-mail como identificador de login e o nome como obrigatório
    # no comando createsuperuser.
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]
    objects = UserManager()

    class Meta:
        """Restrições de banco do modelo User."""

        constraints = [
            # Garante no próprio banco que o perfil seja sempre um dos valores válidos.
            models.CheckConstraint(condition=models.Q(role__in=["COLABORADOR", "TECNICO", "ADMIN"]), name="accounts_user_valid_role"),
        ]

    def save(self, *args, **kwargs):
        """Salva o usuário mantendo perfil e acesso ao /admin sincronizados.

        Regras aplicadas a cada gravação:
        - todo superusuário é obrigatoriamente ADMIN;
        - somente usuários ADMIN recebem is_staff (acesso ao painel /admin).
        """
        if self.is_superuser:
            self.role = self.Role.ADMIN
        self.is_staff = self.role == self.Role.ADMIN
        # Quando o save é parcial (update_fields), inclui role e is_staff para
        # que os ajustes acima também sejam persistidos.
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"role", "is_staff"}
        return super().save(*args, **kwargs)

    def __str__(self):
        """Representa o usuário pelo e-mail."""
        return self.email


class Consent(models.Model):
    """Registro de aceite da política de privacidade (LGPD).

    Cada aceite guarda a versão da política aceita e o momento do aceite,
    servindo como comprovação do consentimento do titular dos dados.
    """

    # Os aceites são removidos junto com o usuário (CASCADE).
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="consents")
    policy_version = models.CharField("versão da política", max_length=30)
    accepted_at = models.DateTimeField("aceito em", auto_now_add=True)

    class Meta:
        """Lista os aceites do mais recente para o mais antigo."""

        ordering = ["-accepted_at"]


class LoginAttempt(models.Model):
    """Controle de tentativas de login e bloqueio temporário por IP.

    O IP é armazenado apenas como hash com salt (pseudonimização/LGPD).
    Existe no máximo um registro por IP (ip_hash é único), que acumula as
    falhas consecutivas e, quando o limite é atingido, a data até a qual o
    IP fica bloqueado. A lógica de bloqueio está em accounts/services.py.
    """

    ip_hash = models.CharField("hash do IP", max_length=64, unique=True)
    failures = models.PositiveIntegerField("falhas consecutivas", default=0)
    last_failure_at = models.DateTimeField("última falha em", null=True, blank=True)
    # Nulo quando o IP não está bloqueado.
    blocked_until = models.DateTimeField("bloqueado até", null=True, blank=True)
    updated_at = models.DateTimeField("atualizado em", auto_now=True)

    class Meta:
        """Nomes legíveis no admin, ordenação e índice para consultas de bloqueio."""

        verbose_name = "tentativa de login"
        verbose_name_plural = "tentativas de login"
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["blocked_until"])]

    def __str__(self):
        """Mostra o início do hash e a quantidade de falhas."""
        return f"{self.ip_hash[:12]}… ({self.failures} falha(s))"

    def seconds_remaining(self, now):
        """Retorna quantos segundos faltam para o fim do bloqueio (0 se não bloqueado)."""
        if not self.blocked_until or self.blocked_until <= now:
            return 0
        return int((self.blocked_until - now).total_seconds())
