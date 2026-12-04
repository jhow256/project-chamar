"""Serializers do app accounts.

Convertem usuários e consentimentos entre objetos do Django e JSON da API,
além de validar os dados recebidos (e-mail, setor e força da senha).
"""

from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework.validators import UniqueValidator
from .models import Consent, User


class UserSerializer(serializers.ModelSerializer):
    """Serializer completo de usuário, usado no cadastro e na gestão de usuários.

    A senha é somente de escrita (nunca retorna na resposta) e passa pelos
    validadores de senha configurados em AUTH_PASSWORD_VALIDATORS.
    """

    # Nome do setor exibido junto ao ID, para o frontend não precisar de outra consulta.
    sector_name = serializers.CharField(source="sector.name", read_only=True)
    password = serializers.CharField(write_only=True, required=True, validators=[validate_password])
    # A unicidade é conferida sem diferenciar maiúsculas de minúsculas. O
    # validador padrão comparava o texto exato antes de validate_email
    # normalizar o valor, e "Ana@X" passava até estourar a restrição do banco (erro 500).
    email = serializers.EmailField(max_length=254, validators=[UniqueValidator(queryset=User.objects.all(), lookup="iexact", message="Já existe um usuário com este e-mail.")])

    class Meta:
        """Campos expostos e campos que o cliente não pode alterar."""

        model = User
        fields = ["id", "email", "name", "role", "sector", "sector_name", "is_active", "is_staff", "anonymized_at", "created_at", "password"]
        # is_staff é derivado do perfil (ver User.save) e anonymized_at só é
        # definido pelo processo de anonimização, por isso são somente leitura.
        read_only_fields = ["id", "sector_name", "is_staff", "anonymized_at", "created_at"]

    def validate_email(self, value):
        """Normaliza o e-mail (sem espaços e em minúsculas) antes de salvar."""
        return value.strip().lower()

    def validate_sector(self, value):
        """Impede vincular o usuário a um setor desativado."""
        if value and not value.active:
            raise serializers.ValidationError("Selecione um setor ativo.")
        return value

    def create(self, validated_data):
        """Cria o usuário pelo UserManager, que aplica o hash na senha."""
        password = validated_data.pop("password")
        return User.objects.create_user(password=password, **validated_data)

    def update(self, instance, validated_data):
        """Atualiza o usuário e, se uma nova senha foi enviada, grava seu hash."""
        password = validated_data.pop("password", None)
        instance = super().update(instance, validated_data)
        if password:
            instance.set_password(password)
            instance.save(update_fields=["password"])
        return instance


class ProfileSerializer(serializers.ModelSerializer):
    """Serializer do perfil do próprio usuário logado.

    O usuário só pode alterar o próprio nome: e-mail, perfil e setor são
    somente leitura para impedir que ele eleve as próprias permissões.
    """

    sector_name = serializers.CharField(source="sector.name", read_only=True)
    class Meta:
        """Campos do perfil e restrições de edição."""

        model = User
        fields = ["id", "email", "name", "role", "sector", "sector_name", "created_at"]
        read_only_fields = ["id", "email", "role", "sector", "sector_name", "created_at"]


class ConsentSerializer(serializers.ModelSerializer):
    """Serializer dos aceites da política de privacidade (LGPD)."""

    class Meta:
        """O cliente informa apenas a versão; ID e data são gerados pelo servidor."""

        model = Consent
        fields = ["id", "policy_version", "accepted_at"]
        read_only_fields = ["id", "accepted_at"]
