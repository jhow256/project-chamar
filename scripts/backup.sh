#!/bin/sh
# Cópia de segurança do Chamar: banco PostgreSQL e anexos dos chamados.
#
# Uso:
#   sh backup.sh           -> faz uma cópia e termina
#   sh backup.sh --loop    -> faz uma cópia a cada BACKUP_INTERVAL_HOURS horas
#                             (modo usado pelo serviço "backup" do docker-compose)
#
# Conexão com o banco pelas variáveis padrão do PostgreSQL:
#   PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE
# Demais variáveis (todas opcionais):
#   BACKUP_DIR            pasta de destino            (padrão: /backups)
#   MEDIA_DIR             pasta dos anexos            (padrão: /media)
#   BACKUP_KEEP_DAYS      dias de retenção das cópias (padrão: 14)
#   BACKUP_INTERVAL_HOURS intervalo no modo --loop    (padrão: 24)
#
# Cada execução gera:
#   chamar_AAAAMMDD_HHMMSS.dump     banco no formato custom do pg_dump
#   anexos_AAAAMMDD_HHMMSS.tar.gz   arquivos anexados (se MEDIA_DIR existir)
# O dump é conferido com "pg_restore --list" antes de ser aceito: um arquivo
# corrompido nunca substitui as cópias boas. Cópias mais antigas que a
# retenção são apagadas ao final.

set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
MEDIA_DIR="${MEDIA_DIR:-/media}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
INTERVAL_HOURS="${BACKUP_INTERVAL_HOURS:-24}"

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') [backup] $*"
}

run_backup() {
    stamp="$(date +%Y%m%d_%H%M%S)"
    mkdir -p "$BACKUP_DIR"
    tmp="$BACKUP_DIR/.chamar_$stamp.dump.tmp"

    # 1) Exporta o banco. O formato custom é compactado e permite restaurar
    #    com pg_restore, inclusive tabela por tabela.
    pg_dump --format=custom --no-owner --file="$tmp"

    # 2) Confere se o arquivo gerado pode ser lido pelo pg_restore.
    if ! pg_restore --list "$tmp" > /dev/null; then
        rm -f "$tmp"
        log "ERRO: o arquivo gerado não pôde ser lido; cópia descartada."
        return 1
    fi
    mv "$tmp" "$BACKUP_DIR/chamar_$stamp.dump"
    log "banco salvo em chamar_$stamp.dump"

    # 3) Compacta os anexos (o banco guarda só o caminho dos arquivos).
    if [ -d "$MEDIA_DIR" ]; then
        tar -czf "$BACKUP_DIR/anexos_$stamp.tar.gz" -C "$MEDIA_DIR" .
        log "anexos salvos em anexos_$stamp.tar.gz"
    fi

    # 4) Retenção: apaga as cópias com mais de KEEP_DAYS dias.
    find "$BACKUP_DIR" -maxdepth 1 -type f \( -name 'chamar_*.dump' -o -name 'anexos_*.tar.gz' \) -mtime +"$KEEP_DAYS" -exec rm -f {} \;
}

if [ "${1:-}" = "--loop" ]; then
    log "modo contínuo: uma cópia a cada $INTERVAL_HOURS hora(s), retenção de $KEEP_DAYS dia(s)."
    while true; do
        # Uma falha é registrada no log, mas não derruba o serviço.
        run_backup || log "ERRO: a cópia falhou; nova tentativa no próximo ciclo."
        sleep "$((INTERVAL_HOURS * 3600))"
    done
else
    run_backup
fi
