"""Endpoints de autenticação, perfil, LGPD e gestão de usuários.

Fluxo de autenticação adotado:
- o login devolve um token de acesso JWT (curta duração) no corpo da resposta
  e grava o token de renovação (refresh) em um cookie HttpOnly, inacessível
  ao JavaScript do navegador;
- a renovação e o logout exigem token CSRF, porque dependem desse cookie;
- falhas de login são contadas por IP e geram bloqueio temporário
  (ver accounts/services.py).

Também expõe endpoints da LGPD (exportação de dados, consentimento,
política de privacidade e anonimização) e o CRUD de usuários para administradores.
"""

import hashlib
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.middleware.csrf import CsrfViewMiddleware, get_token
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from drf_spectacular.utils import OpenApiResponse, OpenApiTypes, extend_schema
from audit.services import audit
from core.permissions import IsAdmin, IsTechnician
from . import services as login_guard
from .models import Consent, User
from .serializers import ConsentSerializer, ProfileSerializer, UserSerializer

class PasswordResetThrottle(UserRateThrottle):
    """Limite de pedidos de recuperação de senha (taxa "password_reset" em settings: 3/hora).

    Conta por usuário logado ou, sem login, pelo IP de origem. O escopo é fixo
    na classe: definido dentro da função da view (como era antes), o DRF não o
    enxergava e o limite nunca era aplicado.
    """

    scope = "password_reset"


# Nome do cookie HttpOnly que guarda o token de renovação (refresh token).
COOKIE = "refresh_token"


def enforce_csrf(request):
    """Executa manualmente a verificação CSRF do Django em uma view da API.

    O DRF não aplica CSRF a requisições autenticadas por JWT. Como refresh e
    logout usam um cookie (enviado automaticamente pelo navegador), é preciso
    validar o CSRF para impedir que outro site dispare essas ações.
    Retorna uma resposta 403 em caso de falha ou None se o token for válido.
    """
    reason = CsrfViewMiddleware(lambda _request: None).process_view(request._request, None, (), {})
    if reason is not None:
        return Response(
            {
                "erro": {
                    "codigo": "CSRF_INVALIDO",
                    "mensagem": "Token CSRF ausente ou inválido. Envie o cookie CSRF e o cabeçalho X-CSRFToken correspondentes.",
                    "detalhes": {},
                }
            },
            status=status.HTTP_403_FORBIDDEN,
        )
    return None


def set_refresh(response, token):
    """Grava o refresh token em um cookie seguro na resposta.

    - httponly: o JavaScript não consegue ler o cookie (proteção contra XSS);
    - samesite=Strict: o navegador não envia o cookie em requisições de outros sites;
    - path: o cookie só é enviado para as rotas de autenticação;
    - max_age: 7 dias, igual à validade do refresh token.
    """
    response.set_cookie(COOKIE, str(token), max_age=7 * 86400, httponly=True, secure=settings.REFRESH_COOKIE_SECURE, samesite="Strict", path="/api/v1/auth/")


def blocked_response(seconds):
    """Monta a resposta HTTP 429 enviada quando o IP está bloqueado por excesso de tentativas."""
    # Arredonda os segundos para cima em minutos (divisão com teto), mínimo de 1.
    minutes = max(1, -(-seconds // 60))
    return Response(
        {
                "erro": {
                    "codigo": "LIMITE_EXCEDIDO",
                    "mensagem": (
                        f"Muitas tentativas de login. Seu acesso está bloqueado por "
                        f"{settings.LOGIN_BLOCK_MINUTES} minutos. Tente novamente em {minutes} minuto(s)."
                    ),
                    "detalhes": {"bloqueado_por_segundos": seconds},
                }
        },
        status=status.HTTP_429_TOO_MANY_REQUESTS,
        # Cabeçalho padrão HTTP que informa ao cliente quando tentar novamente.
        headers={"Retry-After": str(seconds)},
    )


@extend_schema(request={"email": OpenApiTypes.EMAIL, "password": OpenApiTypes.STR}, responses={200: OpenApiTypes.OBJECT})
@api_view(["POST"])
@permission_classes([AllowAny])
def login(request):
    """Autentica o usuário por e-mail e senha.

    Em caso de sucesso, retorna o token de acesso e os dados do perfil, grava
    o refresh token em cookie e garante a emissão do cookie CSRF. Em caso de
    falha, contabiliza a tentativa do IP e informa quantas restam.
    """
    # 1) Recusa a tentativa logo no início se o IP já estiver bloqueado.
    blocked_for = login_guard.check_block(request)
    if blocked_for:
        audit(request, "LOGIN_BLOCKED", "auth", {"bloqueado_por_segundos": blocked_for})
        return blocked_response(blocked_for)

    # 2) Valida as credenciais. Usuários inativos são tratados como credenciais
    # inválidas, sem revelar que a conta existe.
    user = authenticate(request, email=request.data.get("email", "").lower(), password=request.data.get("password", ""))
    if not user or not user.is_active:
        remaining, block_seconds = login_guard.register_failure(request)
        # Esta falha atingiu o limite e gerou o bloqueio.
        if block_seconds:
            audit(request, "LOGIN_BLOCKED", "auth", {"bloqueado_por_segundos": block_seconds})
            return blocked_response(block_seconds)
        audit(request, "LOGIN_FAILED", "auth", {"tentativas_restantes": remaining})
        return Response(
            {
                "erro": {
                    "codigo": "CREDENCIAIS_INVALIDAS",
                    "mensagem": f"E-mail ou senha inválidos. Tentativas restantes: {remaining}.",
                    "detalhes": {"tentativas_restantes": remaining},
                }
            },
            status=401,
        )

    # 3) Login válido: zera as falhas do IP e emite os tokens.
    login_guard.register_success(request)
    refresh = RefreshToken.for_user(user)
    # get_token força o Django a enviar o cookie CSRF, que o frontend usará
    # nas chamadas de refresh e logout.
    get_token(request)
    response = Response({"access": str(refresh.access_token), "user": ProfileSerializer(user).data})
    set_refresh(response, refresh)
    audit(request, "LOGIN", "auth", user=user)
    return response


@extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
@api_view(["POST"])
@permission_classes([AllowAny])
def refresh(request):
    """Emite um novo token de acesso a partir do refresh token guardado no cookie.

    Aplica rotação de tokens: o refresh token usado é colocado na blacklist e
    um novo é emitido, de modo que um token roubado só funcione uma vez.
    """
    csrf_error = enforce_csrf(request)
    if csrf_error:
        return csrf_error
    raw = request.COOKIES.get(COOKIE)
    if not raw:
        return Response({"erro": {"codigo": "REFRESH_AUSENTE", "mensagem": "Sessão de renovação não encontrada.", "detalhes": {}}}, status=401)
    try:
        # Invalida o token antigo e confere se o usuário ainda existe e está ativo.
        old = RefreshToken(raw)
        old.blacklist()
        user = User.objects.get(pk=old["user_id"], is_active=True)
        new = RefreshToken.for_user(user)
    except (TokenError, User.DoesNotExist):
        return Response({"erro": {"codigo": "REFRESH_INVALIDO", "mensagem": "Sessão expirada ou inválida.", "detalhes": {}}}, status=401)
    response = Response({"access": str(new.access_token)})
    set_refresh(response, new)
    return response


@extend_schema(request=None, responses={204: OpenApiResponse(description="Sessão encerrada.")})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout(request):
    """Encerra a sessão: invalida o refresh token e remove o cookie do navegador."""
    csrf_error = enforce_csrf(request)
    if csrf_error:
        return csrf_error
    raw = request.COOKIES.get(COOKIE)
    if raw:
        try:
            RefreshToken(raw).blacklist()
        except TokenError:
            # Token já expirado ou inválido: não há o que invalidar.
            pass
    response = Response(status=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(COOKIE, path="/api/v1/auth/", samesite="Strict")
    if request.user.is_authenticated:
        audit(request, "LOGOUT", "auth")
    return response


@extend_schema(request={"email": OpenApiTypes.EMAIL}, responses={200: OpenApiTypes.OBJECT})
@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PasswordResetThrottle])
def password_reset(request):
    """Solicita a recuperação de senha, enviando um token por e-mail.

    A resposta é sempre a mesma, exista ou não o e-mail, para não permitir
    descobrir quais e-mails estão cadastrados. O endpoint tem limite de
    requisições (escopo "password_reset") para evitar abuso.
    """
    email = request.data.get("email", "").lower()
    user = User.objects.filter(email=email, is_active=True).first()
    if user:
        # Token assinado do Django: deixa de valer quando a senha muda ou expira.
        token = default_token_generator.make_token(user)
        # O link leva à página /redefinir-senha do frontend com o identificador
        # e o token na URL; a página envia os dois para password-reset/confirm/.
        link = f"{settings.FRONTEND_URL.rstrip('/')}/redefinir-senha?uid={user.pk}&token={token}"
        send_mail(
            "Recuperação de senha",
            (
                f"Olá, {user.name}.\n\n"
                "Recebemos um pedido para redefinir a sua senha no Chamar.\n"
                f"Para criar uma nova senha, acesse: {link}\n\n"
                "Se você não fez esse pedido, ignore esta mensagem; sua senha atual continua valendo.\n\n"
                f"Identificador: {user.pk}\nToken de recuperação: {token}"
            ),
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
            fail_silently=True,
        )
    return Response({"mensagem": "Se o e-mail estiver cadastrado, as instruções de recuperação serão enviadas."})


@extend_schema(request={"user_id": OpenApiTypes.UUID, "token": OpenApiTypes.STR, "new_password": OpenApiTypes.STR}, responses={200: OpenApiTypes.OBJECT})
@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([PasswordResetThrottle])
def password_reset_confirm(request):
    """Confirma a recuperação de senha validando o token e definindo a nova senha."""
    user = User.objects.filter(pk=request.data.get("user_id"), is_active=True).first()
    token = request.data.get("token", "")
    new_password = request.data.get("new_password", "")
    # Usuário inexistente e token inválido recebem a mesma resposta genérica.
    if not user or not default_token_generator.check_token(user, token):
        return Response(
            {"erro": {"codigo": "TOKEN_INVALIDO", "mensagem": "Token de recuperação inválido ou expirado.", "detalhes": {}}},
            status=400,
        )
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError as DjangoValidationError
    # Aplica as mesmas regras de força de senha do cadastro e converte o erro
    # do Django para o formato de validação do DRF.
    try:
        validate_password(new_password, user)
    except DjangoValidationError as exc:
        from rest_framework.exceptions import ValidationError
        raise ValidationError({"new_password": list(exc.messages)}) from exc
    user.set_password(new_password)
    user.save(update_fields=["password"])
    audit(request, "PASSWORD_RESET_COMPLETED", f"user:{user.pk}", user=user)
    return Response({"mensagem": "Senha redefinida com sucesso."})


@extend_schema(request=ProfileSerializer, responses=ProfileSerializer)
@api_view(["GET", "PATCH"])
def me(request):
    """Consulta (GET) ou atualiza parcialmente (PATCH) o perfil do usuário logado.

    Atende ao direito de correção de dados da LGPD; os campos editáveis são
    limitados pelo ProfileSerializer.
    """
    if request.method == "PATCH":
        serializer = ProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        audit(request, "PROFILE_UPDATED", f"user:{request.user.pk}")
        return Response(serializer.data)
    return Response(ProfileSerializer(request.user).data)


@extend_schema(responses={200: OpenApiTypes.OBJECT})
@api_view(["GET"])
def data_export(request):
    """Exporta os dados pessoais do usuário logado (direito de portabilidade da LGPD).

    Reúne perfil, consentimentos, chamados abertos por ele e seus comentários.
    """
    user = request.user
    data = {"user": ProfileSerializer(user).data, "consents": ConsentSerializer(user.consents.all(), many=True).data,
            "tickets": list(user.requested_tickets.values("number", "title", "description", "status", "urgency_perceived", "priority", "solution", "rating", "created_at")),
            "comments": list(user.comments.values("ticket__number", "text", "created_at"))}
    audit(request, "PERSONAL_DATA_EXPORTED", f"user:{user.pk}")
    return Response(data)


@extend_schema(request=ConsentSerializer, responses={201: ConsentSerializer})
@api_view(["POST"])
def consent(request):
    """Registra o aceite da política de privacidade pelo usuário logado."""
    serializer = ConsentSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    serializer.save(user=request.user)
    audit(request, "CONSENT_RECORDED", f"user:{request.user.pk}", {"version": serializer.data["policy_version"]})
    return Response(serializer.data, status=201)


@extend_schema(responses={200: OpenApiTypes.OBJECT})
@api_view(["GET"])
@permission_classes([AllowAny])
def privacy_policy(request):
    """Retorna a política de privacidade vigente (endpoint público).

    A versão informada aqui é a que o frontend envia ao registrar o consentimento.
    """
    return Response({
        "version": "1.0.0",
        "title": "Política de Privacidade do Chamar",
        "summary": (
            "Coletamos nome, e-mail, setor e informações necessárias aos chamados para prestar suporte, "
            "controlar acesso, manter segurança e produzir estatísticas. Não informe senhas, CPF, dados de saúde "
            "ou outros dados pessoais sensíveis nos chamados. Você pode corrigir e exportar seus dados; "
            "solicitações de anonimização são executadas pelo administrador conforme a política de retenção."
        ),
        "sharing": "Os dados não são compartilhados com terceiros na demonstração.",
        "contact": settings.DEFAULT_FROM_EMAIL,
    })


@extend_schema(responses={200: OpenApiTypes.OBJECT})
@api_view(["GET"])
@permission_classes([IsTechnician])
def technicians(request):
    """Lista os técnicos ativos (ID e nome), usada para atribuir chamados.

    Retorna apenas o mínimo necessário, sem e-mail ou setor (minimização de dados).
    """
    users = User.objects.filter(role=User.Role.TECHNICIAN, is_active=True).order_by("name")
    return Response([{"id": str(user.id), "name": user.name} for user in users])


class UserViewSet(viewsets.ModelViewSet):
    """CRUD de usuários, restrito a administradores.

    Permite listar, filtrar, criar e editar usuários. A exclusão não é
    oferecida (o método DELETE não está liberado): usuários são desativados e,
    se necessário, anonimizados, preservando o histórico dos chamados.
    """

    # select_related evita uma consulta extra por usuário para buscar o setor.
    # Ordenação fixa por nome: sem ela a paginação pode repetir ou pular usuários.
    queryset = User.objects.select_related("sector").order_by("name", "email")
    serializer_class = UserSerializer
    permission_classes = [IsAdmin]
    filterset_fields = ["role", "sector", "is_active"]
    search_fields = ["name", "email"]
    ordering_fields = ["name", "email", "created_at"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def perform_create(self, serializer):
        """Cria o usuário e registra a ação na auditoria."""
        user = serializer.save()
        audit(self.request, "USER_CREATED", f"user:{user.pk}")

    def perform_update(self, serializer):
        """Atualiza o usuário e audita quais campos foram alterados (nunca a senha)."""
        user = serializer.save()
        safe_fields = sorted(set(serializer.validated_data) - {"password"})
        audit(self.request, "USER_UPDATED", f"user:{user.pk}", {"campos": safe_fields})

    @action(detail=True, methods=["post"])
    def anonymize(self, request, pk=None):
        """Anonimiza os dados pessoais de um usuário inativo (direito de eliminação da LGPD).

        Em vez de excluir o registro, substitui nome e e-mail por valores
        genéricos, remove o setor e invalida a senha. Assim os chamados
        continuam íntegros para estatística, sem identificar a pessoa.
        """
        user = self.get_object()
        # Exige desativação prévia para evitar anonimizar alguém em uso por engano.
        if user.is_active:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"user": "O usuário deve estar inativo antes da anonimização."})
        # Hash irreversível gera um e-mail único (o campo é unique) sem revelar o original.
        digest = hashlib.sha256(f"{settings.SECRET_KEY}:{user.pk}".encode()).hexdigest()
        user.name = "Usuário anonimizado"
        user.email = f"anonimizado-{digest}@invalid.local"
        user.first_name = user.last_name = ""
        user.sector = None
        user.anonymized_at = timezone.now()
        # Impede qualquer login futuro com essa conta.
        user.set_unusable_password()
        user.save()
        audit(request, "USER_ANONYMIZED", f"user:{user.pk}")
        return Response(UserSerializer(user).data)
