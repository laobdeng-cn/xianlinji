#!/usr/bin/env bash
# Start, inspect or remove the local simulated preproduction containers.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PILOT_RELEASE="local"
export PILOT_DB="pilot"
export PILOT_CACHE=0
export PILOT_PORT=18080
export PILOT_SYNC_POLL=5
export PILOT_HOLD_ORDERS=0
compose() { docker compose --project-name xianlinji-wechat-shop-preprod --env-file /dev/null -f "$ROOT/infra/compose.wechat-shop-preprod.yaml" "$@"; }

case "${1:-up}" in
  up)
    compose build api web
    compose up -d --no-build --wait --wait-timeout 120 api web sync alerts
    compose exec -T api python -m app.scripts.wechat_shop_preprod smoke
    printf '%s\n' 'Merchant: http://127.0.0.1:18080/login' 'Platform: http://127.0.0.1:18080/platform-review'
    ;;
  status)
    compose ps -a
    curl -fsS --max-time 8 http://127.0.0.1:18080/health/preprod
    printf '\n'
    ;;
  business-demo)
    compose exec -T api python -m app.scripts.preprod_business_demo
    ;;
  stop)
    compose down
    ;;
  *)
    echo "Usage: $0 [up|status|business-demo|stop]" >&2
    exit 2
    ;;
esac
