"""Tratamento padronizado de erros da API.

Todas as respostas de erro seguem o formato:
{"erro": {"codigo": ..., "mensagem": ..., "detalhes": ...}}
Isso permite que o frontend exiba mensagens em português de forma uniforme.
"""

from rest_framework.exceptions import APIException
from rest_framework.views import exception_handler


class Conflict(APIException):
    """Erro HTTP 409, usado quando a ação conflita com o estado atual do recurso.

    Exemplo: tentar uma transição de status de chamado que não é permitida.
    """

    status_code = 409
    default_detail = "A operação conflita com o estado atual do recurso."
    default_code = "conflito"


def api_exception_handler(exc, context):
    """Converte as exceções do DRF para o formato de erro padrão do projeto.

    Configurado em REST_FRAMEWORK["EXCEPTION_HANDLER"]. A resposta original
    do DRF é mantida em "detalhes" (por exemplo, os erros por campo).
    """
    response = exception_handler(exc, context)
    # Exceções não tratadas pelo DRF seguem o fluxo padrão do Django (erro 500).
    if response is None:
        return response
    # Código e mensagem genérica em português para cada status HTTP comum.
    messages = {
        400: ("DADOS_INVALIDOS", "Os dados informados são inválidos."),
        401: ("NAO_AUTENTICADO", "Autenticação necessária ou token expirado."),
        403: ("PERMISSAO_NEGADA", "Você não tem permissão para acessar este recurso."),
        404: ("NAO_ENCONTRADO", "Recurso não encontrado."),
        409: ("CONFLITO", "A operação conflita com o estado atual do recurso."),
        429: ("LIMITE_EXCEDIDO", "Muitas tentativas. Tente novamente mais tarde."),
    }
    code, message = messages.get(response.status_code, ("ERRO", "Não foi possível processar a solicitação."))
    response.data = {"erro": {"codigo": code, "mensagem": message, "detalhes": response.data}}
    return response
