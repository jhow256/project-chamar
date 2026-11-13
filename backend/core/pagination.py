"""Paginação padrão das listagens da API."""

from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """Pagina os resultados por número de página (?page=N).

    Retorna 20 itens por padrão; o cliente pode pedir outro tamanho com
    ?page_size=, limitado a 100 para não sobrecarregar o servidor.
    """

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100
