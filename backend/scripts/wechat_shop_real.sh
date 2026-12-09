#!/usr/bin/env bash
set -euo pipefail
umask 077
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
real_env="${XIANLINJI_REAL_ENV_FILE:-$root/infra/.env.wechat-shop-real}"
export XIANLINJI_REAL_ENV_FILE="$(cd "$(dirname "$real_env")" && pwd)/$(basename "$real_env")"
compose() {
  docker compose --project-name xianlinji-wechat-shop-real --env-file "$XIANLINJI_REAL_ENV_FILE" \
    -f "$root/infra/compose.wechat-shop-real.yaml" "$@"
}

if [[ "${1:-}" == init ]]; then
  mkdir -p "$root/backend/.private/wechat-shop-real-keys"
  python3 - "$XIANLINJI_REAL_ENV_FILE" <<'PY'
from pathlib import Path
from secrets import token_urlsafe
import sys

env = Path(sys.argv[1])
try:
    with env.open("x", encoding="utf-8") as file:
        file.write(f"""POSTGRES_PASSWORD={token_urlsafe(36)}
JWT_SECRET={token_urlsafe(48)}
REAL_PORT=18081
# Set real credentials here on the controlled deployment host.
WECHAT_APPID=
WECHAT_APPSECRET=
# Optional adapters for the dedicated trial. Leave both settings empty until a test adapter is ready.
CONSUMER_SMS_GATEWAY_URL=
CONSUMER_SMS_GATEWAY_TOKEN=
CARRIER_TRACKING_URL=
CARRIER_TRACKING_TOKEN=
WECHAT_SHOP_CREDENTIALS='{{}}'
WECHAT_SHOP_PILOT_TEST_CONSUMER_IDS='[]'
WECHAT_PAY_ENABLED=false
WECHAT_PAY_MCHID=
WECHAT_PAY_MERCHANT_SERIAL=
WECHAT_PAY_PRIVATE_KEY_PATH=/run/wechat-pay/apiclient_key.pem
WECHAT_PAY_PUBLIC_KEY_PATH=/run/wechat-pay/wechatpay_public_key.pem
WECHAT_PAY_PUBLIC_KEY_ID=
WECHAT_PAY_APIV3_KEY=
WECHAT_PAY_NOTIFY_URL=
WECHAT_PAY_REFUND_NOTIFY_URL=
WECHAT_SHIPPING_ENABLED=false
""")
except FileExistsError:
    print("已有真实联调配置文件，保留现有内容。")
else:
    print("已创建独立的真实联调配置文件。")
PY
  exit
fi

case "${1:-}" in
  up)
    compose config --quiet
    compose build api web
    compose up -d --no-build --wait --wait-timeout 120 api web sync alerts expiry
    compose port web 80
    ;;
  status)
    compose ps -a
    ;;
  check)
    shift
    compose exec -T api python -m app.scripts.check_wechat_shop_real "$@"
    ;;
  shipping-pass)
    shift
    compose exec -T api python -m app.scripts.report_wechat_shipping "$@"
    ;;
  build-miniapp)
    shift
    bash "$root/backend/scripts/build_wechat_shop_real_miniapp.sh" "$@"
    ;;
  setup-merchant)
    shift
    compose exec api python -m app.scripts.setup_merchant --apply "$@"
    ;;
  setup-platform-admin)
    compose exec api python -m app.scripts.setup_platform_admin --apply
    ;;
  stop)
    compose down
    ;;
  *)
    printf '%s\n' "Usage: $0 {init|up|status|check|shipping-pass|build-miniapp|setup-merchant|setup-platform-admin|stop}" >&2
    exit 2
    ;;
esac
