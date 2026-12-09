#!/usr/bin/env bash
# Upgrade and restore synthetic 0030 data in a disposable PostgreSQL container.
set -euo pipefail
umask 077
backend="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$backend"
python="${P0_PYTHON:-$backend/.venv/bin/python}"
if [ ! -x "$python" ]; then
  echo "请先准备 backend/.venv，或提供可执行的 P0_PYTHON。" >&2
  exit 2
fi
mkdir -p "$backend/.private"
evidence="$(mktemp -d "$backend/.private/p0-migration.XXXXXXXX")"
mkdir "$evidence/media" "$evidence/restored-media"
echo "演练证据目录 $evidence"

export POSTGRES_USER=p0_test POSTGRES_DB=p0_rehearsal POSTGRES_HOST=127.0.0.1
export POSTGRES_PASSWORD="$("$python" -c 'import secrets; print(secrets.token_urlsafe(32))')"
export JWT_SECRET="$("$python" -c 'import secrets; print(secrets.token_urlsafe(48))')"
export REDIS_URL=redis://127.0.0.1:1/0 WECHAT_PAY_ENABLED=false WECHAT_SHIPPING_ENABLED=false
export PYTHONPATH="$backend"
container="$(docker run -d --name "xianlinji-$(basename "$evidence")" \
  -p 127.0.0.1::5432 -e POSTGRES_USER -e POSTGRES_DB -e POSTGRES_PASSWORD postgres:17-alpine)"
trap 'docker rm -fv "$container" >/dev/null' EXIT
for attempt in {1..30}; do
  if docker exec "$container" pg_isready -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null; then
    break
  fi
  sleep 1
done
docker exec "$container" pg_isready -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"
address="$(docker port "$container" 5432/tcp)"
export POSTGRES_PORT="${address##*:}"

{
  "$python" -m alembic upgrade 20261122_0030
  "$python" scripts/p0_migration_smoke.py seed "$evidence/media"
  docker exec "$container" pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB" > "$evidence/0030.dump"
  tar -C "$evidence/media" -czf "$evidence/0030-media.tar.gz" .
  docker exec -i "$container" pg_restore --list < "$evidence/0030.dump" > "$evidence/backup-contents.txt"

  "$python" -m alembic upgrade head
  "$python" -m alembic upgrade head
  "$python" -m alembic current --check-heads
  "$python" scripts/p0_migration_smoke.py verify-upgrade "$evidence/media"

  docker exec "$container" createdb -U "$POSTGRES_USER" p0_restore
  docker exec -i "$container" pg_restore --exit-on-error --single-transaction -U "$POSTGRES_USER" \
    -d p0_restore < "$evidence/0030.dump"
  tar -C "$evidence/restored-media" -xzf "$evidence/0030-media.tar.gz"
  POSTGRES_DB=p0_restore "$python" scripts/p0_migration_smoke.py verify-backup "$evidence/restored-media"
} 2>&1 | tee "$evidence/rehearsal.log"
echo "演练通过，日志和样本备份已保存至 $evidence"
