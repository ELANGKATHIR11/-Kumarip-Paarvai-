#!/usr/bin/env bash
# KKH-25 Automated PostgreSQL Backup (compressed, 7-day retention for low SSD footprint)
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/kkh25_${STAMP}.sql.gz"

mkdir -p "$BACKUP_DIR"
docker exec kkh25-db pg_dump -U "${POSTGRES_USER:-kkh25}" "${POSTGRES_DB:-kkh25}" | gzip -9 > "$OUT_FILE"
find "$BACKUP_DIR" -name "kkh25_*.sql.gz" -type f -mtime +"$RETENTION_DAYS" -delete
echo "Backup written: $OUT_FILE ($(du -h "$OUT_FILE" | cut -f1))"
