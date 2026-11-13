"""Formatação dos logs da aplicação em JSON (configurada em settings.LOGGING)."""

import json
import logging
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    """Formata logs sem incluir corpos de requisição, tokens ou credenciais.

    Cada linha de log vira um objeto JSON com data/hora em UTC, nível,
    nome do logger e mensagem, o que facilita a leitura por ferramentas
    de monitoramento.
    """

    def format(self, record):
        """Converte um registro de log em uma string JSON."""
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Inclui o rastreamento da pilha quando o log vem de uma exceção.
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        # ensure_ascii=False preserva os acentos das mensagens em português.
        return json.dumps(payload, ensure_ascii=False)
