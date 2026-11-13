"""
Configuração ASGI do projeto.

Expõe a aplicação ASGI na variável ``application``, usada por servidores
assíncronos (como Uvicorn ou Daphne). Em produção o projeto roda via WSGI
com Gunicorn; este arquivo é mantido para compatibilidade.

Documentação:
https://docs.djangoproject.com/en/6.0/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

# Indica ao Django qual módulo de configurações usar, caso não esteja definido.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_asgi_application()
