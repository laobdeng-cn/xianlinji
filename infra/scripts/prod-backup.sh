#!/usr/bin/env bash
# 自戎贡耕 · 生产 PostgreSQL 自动压缩备份与过期清理脚本
#
# 手动执行：
#   bash infra/scripts/prod-backup.sh
#
# 推荐每日凌晨 03:30 写入服务器 crontab：
#   30 3 * * * cd /opt/zironggonggeng && bash infra/scripts/prod-backup.sh >> /var/log/zironggonggeng-backup.log 2>&1
#
# 恢复命令示例（请在维护窗口执行）：
#   gunzip -c infra/backups/zironggonggeng_YYYYMMDD_HHMMSS.sql.gz \
#     | docker compose --env-file infra/.env.prod -f infra/compose.prod.yaml exec -T postgres \
#         psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
ENV_FILE="${PROD_ENV_FILE:-$REPO_ROOT/infra/.env.prod}"
BACKUP_DIR="${BACKUP_DIR:-$REPO_ROOT/infra/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "[ERROR] 未找到生产环境文件：$ENV_FILE" >&2
  exit 1
fi

get_env() {
  local key="$1"
  local line
  line=$(grep -E "^${key}=" "$ENV_FILE" | tail -n 1 || true)
  local val="${line#*=}"
  val="${val%\"}"
  val="${val#\"}"
  val="${val%\'}"
  val="${val#\'}"
  echo "$val"
}

PG_USER="$(get_env POSTGRES_USER)"
PG_USER="${PG_USER:-zironggonggeng}"
PG_DB="$(get_env POSTGRES_DB)"
PG_DB="${PG_DB:-zironggonggeng}"

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

STAMP="$(date +%Y%m%d_%H%M%S)"
OUT_FILE="$BACKUP_DIR/${PG_DB}_${STAMP}.sql.gz"

echo "[$(date -Iseconds)] 开始备份数据库 $PG_DB -> $OUT_FILE"
docker compose --env-file "$ENV_FILE" -f "$REPO_ROOT/infra/compose.prod.yaml" \
  exec -T postgres pg_dump -U "$PG_USER" -d "$PG_DB" --clean --if-exists --no-owner \
  | gzip -9 > "$OUT_FILE"

chmod 600 "$OUT_FILE"
SIZE="$(du -h "$OUT_FILE" | awk '{print $1}')"
echo "[$(date -Iseconds)] 备份完成：$OUT_FILE ($SIZE)"

# 清理超过保留天数的历史备份
DELETED=$(find "$BACKUP_DIR" -type f -name "${PG_DB}_*.sql.gz" -mtime "+${RETENTION_DAYS}" -print -delete | wc -l | tr -d ' ')
echo "[$(date -Iseconds)] 已清理超过 ${RETENTION_DAYS} 天的旧备份：${DELETED} 个"
