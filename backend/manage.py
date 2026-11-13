#!/usr/bin/env python
"""Utilitário de linha de comando do Django para tarefas administrativas.

Exemplos: aplicar migrations (migrate), criar superusuário
(createsuperuser), executar comandos próprios como seed_initial_data.
"""
import os
import sys


def main():
    """Configura o módulo de settings e executa o comando informado na linha de comando."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        # Erro comum quando o ambiente virtual não está ativado.
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
