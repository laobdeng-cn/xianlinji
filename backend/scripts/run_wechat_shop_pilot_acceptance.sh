#!/usr/bin/env bash
# Use a new test database, per-run Redis and temporary build output.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PY="$ROOT/backend/.venv/bin/python"
COMPOSE="$ROOT/infra/compose.e2e.yaml"
if [[ ! -x "$PY" || ! -d "$ROOT/apps/merchant-admin/node_modules" || ! -d "$ROOT/apps/miniapp/node_modules" ]]; then
  echo "Install the project's backend and frontend dependencies before running pilot acceptance." >&2
  exit 1
fi

RUN_DB="$("$PY" -c 'from uuid import uuid4; print("shop_pilot_" + uuid4().hex[:16])')"
BUILD_DIR="$(mktemp -d "${TMPDIR:-/tmp}/xianlinji-shop-pilot.XXXXXXXX")"
TEST_REDIS=""
DB_CREATED=""
cleanup() {
  if [[ -n "$TEST_REDIS" ]]; then docker rm -f "$TEST_REDIS" >/dev/null 2>&1 || true; fi
  if [[ -n "$DB_CREATED" ]]; then
    docker compose -f "$COMPOSE" exec -T postgres dropdb -U xianlinji_e2e "$RUN_DB" || true
  fi
  rm -rf -- "$BUILD_DIR"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

docker compose -f "$COMPOSE" up -d --wait postgres
docker compose -f "$COMPOSE" exec -T postgres createdb -U xianlinji_e2e "$RUN_DB"
DB_CREATED=1
TEST_REDIS="$(docker run --rm --detach --publish 127.0.0.1::6379 redis:8-alpine)"
REDIS_PORT="$(docker port "$TEST_REDIS" 6379/tcp | awk -F: 'NR == 1 {print $NF}')"
for _ in {1..15}; do
  if docker exec "$TEST_REDIS" redis-cli ping >/dev/null 2>&1; then break; fi
  sleep 1
done
docker exec "$TEST_REDIS" redis-cli ping >/dev/null

export POSTGRES_USER=xianlinji_e2e
export POSTGRES_PASSWORD=only_phase6c1_disposable_test_password
export POSTGRES_DB="$RUN_DB"
export POSTGRES_HOST=127.0.0.1
export POSTGRES_PORT=15432
export REDIS_URL="redis://127.0.0.1:$REDIS_PORT/0"
export JWT_SECRET=local-wechat-shop-pilot-only-deterministic-test-key-0123456789
export WECHAT_SHOP_CREDENTIALS='{}'
export WECHAT_APPID=''
export WECHAT_APPSECRET=''
export WECHAT_PAY_ENABLED=false
export WECHAT_SHIPPING_ENABLED=false
export CONSUMER_DEV_AUTH_ENABLED=false
export XIANLINJI_RUN_DB_TESTS=1

echo "1/3  Isolated API acceptance"
cd "$ROOT/backend"
"$PY" -m alembic upgrade head
PYTHONPATH="$ROOT/backend:$ROOT/backend/tests" "$PY" -m unittest -v \
  test_live_db.LiveDatabaseTests test_wechat_shop_real_preflight.RealShopPreflightTests

echo "2/3  Merchant and platform"
cd "$ROOT/apps/merchant-admin"
npm run test:unit -- --run
npm run type-check
npm run build-only -- --outDir "$BUILD_DIR/admin"

echo "3/3  WeChat mini program"
cd "$ROOT/apps/miniapp"
npm run type-check
npm run build:mp-weixin -- --outDir "$BUILD_DIR/mp-weixin"
test -s "$BUILD_DIR/mp-weixin/app.json"
echo "Pilot automation passed. Real WeChat verification is tracked on the readiness page."
