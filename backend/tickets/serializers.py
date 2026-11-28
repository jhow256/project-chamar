"""Serializers do app tickets.

Convertem chamados, categorias, comentários, anexos e histórico para JSON
e validam os dados recebidos. Destaque para a validação de anexos, que
confere o conteúdo real do arquivo e não apenas a extensão.
"""

from pathlib import Path

from PIL import Image, UnidentifiedImageError
from rest_framework import serializers

from .models import Attachment, Category, Comment, Ticket, TicketHistory

# Tipo MIME esperado para cada extensão de arquivo aceita nos anexos.
EXTENSION_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".pdf": "application/pdf"}


class CategorySerializer(serializers.ModelSerializer):
    """Serializer das categorias de chamado."""

    class Meta:
        """Campos expostos; ID e data de criação são gerados pelo servidor."""

        model = Category
        fields = ["id", "name", "active", "created_at"]
        read_only_fields = ["id", "created_at"]


class CommentSerializer(serializers.ModelSerializer):
    """Serializer dos comentários; o autor é definido pela view a partir do usuário logado."""

    author_name = serializers.CharField(source="author.name", read_only=True)

    class Meta:
        """O cliente envia apenas o texto; os demais campos são somente leitura."""

        model = Comment
        fields = ["id", "author_name", "text", "created_at"]
        read_only_fields = ["id", "author_name", "created_at"]


class AttachmentSerializer(serializers.ModelSerializer):
    """Serializer de upload e listagem de anexos.

    O arquivo é somente de escrita: na resposta não se expõe o caminho
    interno, e sim uma URL de download que passa pela verificação de permissão.
    """

    download_url = serializers.SerializerMethodField()
    file = serializers.FileField(write_only=True)
    # Campo interno usado para repassar à view o tipo MIME detectado na validação.
    detected_mime_type = serializers.CharField(write_only=True, required=False)

    class Meta:
        """Campos do anexo; os metadados são preenchidos pelo servidor."""

        model = Attachment
        fields = ["id", "file", "detected_mime_type", "original_name", "mime_type", "size_bytes", "created_at", "download_url"]
        read_only_fields = ["id", "original_name", "mime_type", "size_bytes", "created_at", "download_url"]

    def validate_file(self, file):
        """Valida tamanho, extensão, tipo declarado e conteúdo real do arquivo.

        As verificações em camadas impedem, por exemplo, que um executável
        renomeado para .png seja aceito:
        1. tamanho máximo de 5 MiB;
        2. extensão entre PNG, JPG, JPEG e PDF;
        3. Content-Type enviado pelo navegador compatível com a extensão;
        4. conteúdo: PDF com cabeçalho e marcador de fim válidos; imagens
           abertas e verificadas pela biblioteca Pillow;
        5. tipo detectado pelo conteúdo igual ao esperado pela extensão.
        """
        if file.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("O arquivo deve ter no máximo 5 MiB.")
        ext = Path(file.name).suffix.lower()
        expected_mime = EXTENSION_MIME.get(ext)
        if not expected_mime:
            raise serializers.ValidationError("Envie apenas PNG, JPG, JPEG ou PDF válido.")
        if file.content_type != expected_mime:
            raise serializers.ValidationError("O tipo de conteúdo informado não corresponde à extensão.")
        try:
            if ext == ".pdf":
                # Todo PDF começa com "%PDF-" e termina com "%%EOF"; procura o
                # marcador final nos últimos 2 KB para detectar arquivos truncados.
                content = file.read()
                if not content.startswith(b"%PDF-") or b"%%EOF" not in content[-2048:]:
                    raise serializers.ValidationError("O conteúdo do PDF é inválido ou está incompleto.")
                detected_mime = "application/pdf"
            else:
                # verify() checa a integridade da imagem sem decodificá-la por completo.
                image = Image.open(file)
                image.verify()
                detected_mime = Image.MIME.get(image.format)
                if detected_mime not in ("image/png", "image/jpeg"):
                    raise serializers.ValidationError("O conteúdo da imagem é inválido.")
        except (UnidentifiedImageError, OSError):
            raise serializers.ValidationError("O conteúdo do arquivo é inválido.")
        finally:
            # Volta o ponteiro ao início para que o arquivo possa ser salvo depois da leitura.
            file.seek(0)
        if detected_mime != expected_mime:
            raise serializers.ValidationError("O conteúdo do arquivo não corresponde à extensão.")
        file.detected_mime_type = detected_mime
        return file

    def validate(self, attrs):
        """Copia o tipo MIME detectado para os dados validados, para uso na view."""
        file = attrs.get("file")
        if file:
            attrs["detected_mime_type"] = file.detected_mime_type
        return attrs

    def create(self, validated_data):
        """Cria o anexo descartando o campo auxiliar, que não existe no model."""
        validated_data.pop("detected_mime_type", None)
        return super().create(validated_data)

    def get_download_url(self, obj):
        """Monta a URL absoluta do endpoint protegido de download do anexo."""
        return self.context["request"].build_absolute_uri(f"/api/v1/attachments/{obj.pk}/download/")


class HistorySerializer(serializers.ModelSerializer):
    """Serializer somente de leitura do histórico de status de um chamado."""

    changed_by_name = serializers.CharField(source="changed_by.name", read_only=True)

    class Meta:
        """Campos exibidos na linha do tempo do chamado."""

        model = TicketHistory
        fields = ["id", "previous_status", "new_status", "changed_by_name", "details", "created_at"]


class TicketSerializer(serializers.ModelSerializer):
    """Serializer principal do chamado.

    Na abertura, o colaborador informa título, descrição, categoria, tipo de
    equipamento e urgência percebida. Status, técnico, solução e avaliação
    são alterados apenas por ações específicas da view, e a prioridade final
    só pode ser editada por técnicos e administradores.
    """

    # A urgência percebida é obrigatória na abertura do chamado.
    urgency_perceived = serializers.ChoiceField(choices=Ticket.Priority.choices, required=True)
    # Nomes das relações, para o frontend exibir sem consultas adicionais.
    requester_name = serializers.CharField(source="requester.name", read_only=True)
    technician_name = serializers.CharField(source="technician.name", read_only=True)
    sector_name = serializers.CharField(source="sector.name", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    equipment_type_name = serializers.CharField(source="equipment_type.name", read_only=True)

    class Meta:
        """Campos do chamado; os de controle do fluxo de atendimento são somente leitura."""

        model = Ticket
        fields = ["id", "number", "title", "description", "status", "urgency_perceived", "priority", "requester_name", "technician", "technician_name", "sector", "sector_name", "category", "category_name", "equipment_type", "equipment_type_name", "solution", "rating", "created_at", "updated_at", "resolved_at", "deleted_at"]
        read_only_fields = ["id", "number", "status", "priority", "requester_name", "technician", "technician_name", "sector", "sector_name", "equipment_type_name", "solution", "rating", "created_at", "updated_at", "resolved_at", "deleted_at"]

    def get_fields(self):
        """Libera a edição do campo priority somente para técnicos e administradores."""
        fields = super().get_fields()
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user and user.is_authenticated and (user.is_superuser or user.role in ("TECNICO", "ADMIN")):
            fields["priority"].read_only = False
        return fields

    def validate_category(self, value):
        """Impede usar uma categoria desativada."""
        if not value.active:
            raise serializers.ValidationError("Selecione uma categoria ativa.")
        return value

    def validate_equipment_type(self, value):
        """Impede usar um tipo de equipamento desativado (o campo é opcional)."""
        if value and not value.active:
            raise serializers.ValidationError("Selecione um tipo de equipamento ativo.")
        return value

    def validate_description(self, value):
        """Exige uma descrição mínima e orienta a não incluir dados sensíveis (LGPD)."""
        if len(value.strip()) < 10:
            raise serializers.ValidationError("Descreva o problema com pelo menos 10 caracteres, sem incluir dados pessoais sensíveis.")
        return value


class ConfirmDuplicateSerializer(serializers.Serializer):
    """Corpo de POST /tickets/<id>/confirm-duplicate/: o chamado que duplica o chamado da URL."""

    duplicate_ticket_id = serializers.IntegerField(min_value=1)
