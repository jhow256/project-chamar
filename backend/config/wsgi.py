"""
Configuração WSGI do projeto.

Expõe a aplicação WSGI na variável ``application``. É o ponto de entrada
usado pelo Gunicorn (``config.wsgi:application``) para servir a API.

Documentação:
https://docs.djangoproject.com/en/6.0/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

# Indica ao Django qual módulo de configurações usar, caso não esteja definido.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_wsgi_application()
