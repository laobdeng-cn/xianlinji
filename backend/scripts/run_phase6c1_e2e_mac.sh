#!/usr/bin/env bash
# Phase 6C.1: dedicated E2E postgres on 15432 (not the regular 5432).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PY="$ROOT/backend/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  echo "Set up backend/.venv with the existing project requirements first." >&2
  exit 1
fi
export POSTGRES_USER=xianlinji_e2e
export POSTGRES_PASSWORD=only_phase6c1_disposable_test_password
export POSTGRES_DB=xianlinji_e2e
export POSTGRES_HOST=127.0.0.1
export POSTGRES_PORT=15432
export REDIS_URL=redis://127.0.0.1:16379/0
export JWT_SECRET=only-phase6c1-e2e-local-never-production-0123456789
export WECHAT_PAY_ENABLED=false
export CONSUMER_DEV_AUTH_ENABLED=false
export XIANLINJI_RUN_DB_TESTS=1
export XIANLINJI_E2E_TESTS=1

docker compose -f "$ROOT/infra/compose.e2e.yaml" up -d --wait
cd "$ROOT/backend"
"$PY" -m alembic upgrade head
"$PY" -m alembic current
"$PY" -m unittest discover -s tests -p 'test_phase6c1_e2e_db.py' -v
echo "Phase 6C.1 isolated E2E passed. The separate test containers remain running."
