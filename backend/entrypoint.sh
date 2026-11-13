#!/bin/sh
# Script executado toda vez que o container do backend inicia.
# Prepara o banco e os arquivos estáticos e, por fim, sobe o servidor da API.

# -e: interrompe o script no primeiro comando que falhar;
# -u: trata o uso de variáveis não definidas como erro.
set -eu
# Aplica as migrations pendentes, criando ou atualizando as tabelas do banco.
python manage.py migrate --noinput
# Carrega catálogos e usuários iniciais (idempotente: não duplica registros).
python manage.py seed_initial_data
# Copia os arquivos estáticos (admin e Swagger) para STATIC_ROOT, servidos pelo WhiteNoise.
python manage.py collectstatic --noinput
# Inicia o Gunicorn (servidor WSGI de produção) na porta 8000 com N workers
# (padrão 3, ajustável por GUNICORN_WORKERS). O "exec" substitui o shell
# pelo Gunicorn, para que ele receba diretamente os sinais de parada do Docker.
exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers "${GUNICORN_WORKERS:-3}" --timeout 60
