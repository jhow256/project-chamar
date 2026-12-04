#!/bin/sh
# Restauração de uma cópia de segurança do Chamar.
#
# Uso:
#   sh restore.sh /backups/chamar_AAAAMMDD_HHMMSS.dump [/backups/anexos_AAAAMMDD_HHMMSS.tar.gz]
#
# Conexão com o banco pelas variáveis PGHOST, PGPORT, PGUSER, PGPASSWORD e
# PGDATABASE (o banco de destino precisa existir). MEDIA_DIR indica onde os
# anexos serão extraídos (padrão: /media).
#
# Com o docker-compose (pare antes o backend para ninguém gravar durante a restauração):
#   docker compose stop backend scheduler
#   docker compose run --rm restore /backups/chamar_X.dump /backups/anexos_X.tar.gz
#   docker compose start backend scheduler
# (o serviço "restore" fica no perfil "manual" e nunca sobe sozinho)
#
# A restauração roda em uma única transação: se qualquer passo falhar, o
# banco continua exatamente como estava antes.

set -eu

DUMP="${1:-}"
MEDIA_ARCHIVE="${2:-}"
MEDIA_DIR="${MEDIA_DIR:-/media}"

if [ -z "$DUMP" ] || [ ! -f "$DUMP" ]; then
    echo "Uso: restore.sh ARQUIVO.dump [ANEXOS.tar.gz]" >&2
    exit 1
fi

echo "Restaurando o banco \"${PGDATABASE:-}\" a partir de $DUMP ..."
# --clean --if-exists: apaga os objetos atuais antes de recriá-los;
# --single-transaction: tudo ou nada; --no-owner: ignora o dono original.
pg_restore --clean --if-exists --no-owner --single-transaction --dbname="${PGDATABASE}" "$DUMP"
echo "Banco restaurado."

if [ -n "$MEDIA_ARCHIVE" ]; then
    mkdir -p "$MEDIA_DIR"
    tar -xzf "$MEDIA_ARCHIVE" -C "$MEDIA_DIR"
    echo "Anexos restaurados em $MEDIA_DIR."
fi
