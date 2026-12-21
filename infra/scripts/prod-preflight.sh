#!/usr/bin/env bash
# 自戎贡耕 · 生产环境上线前配置预检与上线后 HTTPS 探活脚本
#
# 用法：
#   1) 上线前离线配置核验：
#      bash infra/scripts/prod-preflight.sh infra/.env.prod
#   2) 上线后附加公网 HTTPS 探活与网关隔离核验：
#      bash infra/scripts/prod-preflight.sh infra/.env.prod --live

set -euo pipefail

ENV_FILE="${1:-infra/.env.prod}"
LIVE_MODE="0"
if [[ "${2:-}" == "--live" ]]; then
  LIVE_MODE="1"
fi

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

FAILURES=0
WARNINGS=0

pass() { printf "${GREEN}[PASS]${NC} %s\n" "$1"; }
warn() { printf "${YELLOW}[WARN]${NC} %s\n" "$1"; WARNINGS=$((WARNINGS + 1)); }
fail() { printf "${RED}[FAIL]${NC} %s\n" "$1"; FAILURES=$((FAILURES + 1)); }

if [[ ! -f "$ENV_FILE" ]]; then
  echo "错误：未找到环境文件 $ENV_FILE"
  echo "请先执行：cp infra/.env.prod.example infra/.env.prod && chmod 600 infra/.env.prod"
  exit 1
fi

# Safely read KEY=VALUE pairs without executing shell commands inside the env file
get_env() {
  local key="$1"
  local line
  line=$(grep -E "^${key}=" "$ENV_FILE" | tail -n 1 || true)
  if [[ -z "$line" ]]; then
    echo ""
    return
  fi
  local val="${line#*=}"
  val="${val%\"}"
  val="${val#\"}"
  val="${val%\'}"
  val="${val#\'}"
  echo "$val"
}

is_placeholder() {
  local v="$1"
  [[ -z "$v" || "$v" == *"REPLACE_WITH"* || "$v" == *"your-domain.com"* || "$v" == "wx0000000000000000" ]]
}

echo "============================================================"
echo " 自戎贡耕 · 生产环境上线预检 ($ENV_FILE)"
echo "============================================================"

# 1. File permission check
PERM=$(stat -c '%a' "$ENV_FILE" 2>/dev/null || stat -f '%Lp' "$ENV_FILE" 2>/dev/null || echo "unknown")
if [[ "$PERM" == "600" || "$PERM" == "400" ]]; then
  pass "环境文件权限安全 ($PERM)"
else
  warn "环境文件权限为 ${PERM}，建议执行 chmod 600 ${ENV_FILE}"
fi

# 2. Domains & TLS
SHOP_DOMAIN=$(get_env SHOP_DOMAIN)
ADMIN_DOMAIN=$(get_env ADMIN_DOMAIN)
TLS_EMAIL=$(get_env TLS_EMAIL)

if is_placeholder "$SHOP_DOMAIN" || [[ "$SHOP_DOMAIN" != *.* ]]; then
  fail "SHOP_DOMAIN 未配置为真实域名（当前：${SHOP_DOMAIN}）"
else
  pass "消费端域名：$SHOP_DOMAIN"
fi

if is_placeholder "$ADMIN_DOMAIN" || [[ "$ADMIN_DOMAIN" != *.* ]]; then
  fail "ADMIN_DOMAIN 未配置为真实域名（当前：${ADMIN_DOMAIN}）"
elif [[ "$ADMIN_DOMAIN" == "$SHOP_DOMAIN" ]]; then
  fail "ADMIN_DOMAIN 不应与 SHOP_DOMAIN 相同，请使用独立子域名隔离管理端与消费端"
else
  pass "管理端域名：$ADMIN_DOMAIN"
fi

if is_placeholder "$TLS_EMAIL" || [[ "$TLS_EMAIL" != *@*.* ]]; then
  fail "TLS_EMAIL 未配置有效邮箱（用于 Let's Encrypt 证书通知）"
else
  pass "TLS 证书邮箱：$TLS_EMAIL"
fi

# 3. Core secrets
POSTGRES_PASSWORD=$(get_env POSTGRES_PASSWORD)
JWT_SECRET=$(get_env JWT_SECRET)

if is_placeholder "$POSTGRES_PASSWORD" || [[ "${#POSTGRES_PASSWORD}" -lt 16 ]]; then
  fail "POSTGRES_PASSWORD 未设置或长度不足 16 位（建议 openssl rand -hex 24）"
else
  pass "POSTGRES_PASSWORD 强度达标（${#POSTGRES_PASSWORD} 字符）"
fi

if is_placeholder "$JWT_SECRET" || [[ "${#JWT_SECRET}" -lt 32 ]]; then
  fail "JWT_SECRET 未设置或长度不足 32 位（建议 openssl rand -hex 32）"
else
  pass "JWT_SECRET 强度达标（${#JWT_SECRET} 字符）"
fi

# 4. Production safety flags
for flag in CONSUMER_DEV_AUTH_ENABLED WALLET_DEMO_TOPUP_ENABLED SOCIAL_GIFT_ENABLED SUBSCRIPTION_BOX_ENABLED AFFILIATE_MANUAL_PAYOUT_ENABLED AFFILIATE_SANDBOX_PAYOUT_ENABLED; do
  val=$(get_env "$flag" | tr '[:upper:]' '[:lower:]')
  if [[ "$val" == "true" || "$val" == "1" ]]; then
    fail "生产安全红线违规：${flag} 必须为 false（当前：${val}）"
  else
    pass "生产安全项 $flag=false"
  fi
done

# 5. Private membership gate (must be explicitly enabled in production)
GATE=$(get_env PRIVATE_MEMBERSHIP_GATE_ENABLED | tr '[:upper:]' '[:lower:]')
if [[ "$GATE" == "true" || "$GATE" == "1" ]]; then
  pass "私域会员推荐邀请门禁已显式开启（PRIVATE_MEMBERSHIP_GATE_ENABLED=${GATE}）"
else
  fail "生产安全红线违规：PRIVATE_MEMBERSHIP_GATE_ENABLED 必须显式设为 true（当前：${GATE:-未配置}），禁止以关闭或默认状态上线"
fi

# 6. Object storage
MEDIA_BACKEND=$(get_env MEDIA_STORAGE_BACKEND | tr '[:upper:]' '[:lower:]')
if [[ "$MEDIA_BACKEND" == "s3" ]]; then
  S3_EP=$(get_env MEDIA_S3_ENDPOINT)
  S3_BK=$(get_env MEDIA_S3_BUCKET)
  S3_AK=$(get_env MEDIA_S3_ACCESS_KEY)
  S3_SK=$(get_env MEDIA_S3_SECRET_KEY)
  S3_CDN=$(get_env MEDIA_PUBLIC_BASE_URL)
  if is_placeholder "$S3_EP" || is_placeholder "$S3_BK" || is_placeholder "$S3_AK" || is_placeholder "$S3_SK"; then
    fail "MEDIA_STORAGE_BACKEND=s3 但 MEDIA_S3_ENDPOINT / BUCKET / ACCESS_KEY / SECRET_KEY 存在未填或占位符"
  else
    pass "云对象存储配置完整（Bucket: ${S3_BK}, Endpoint: ${S3_EP}）"
  fi
  if is_placeholder "$S3_CDN"; then
    warn "未配置 MEDIA_PUBLIC_BASE_URL（图片将经由后端代理或重定向，建议绑定 HTTPS CDN 加速域名）"
  else
    pass "对象存储公网 CDN：$S3_CDN"
  fi
else
  warn "MEDIA_STORAGE_BACKEND=${MEDIA_BACKEND:-local}（本地磁盘卷模式，正式高并发上线建议切 s3 + CDN）"
fi

# 7. WeChat Miniapp Login
WX_APPID=$(get_env WECHAT_APPID)
WX_SECRET=$(get_env WECHAT_APPSECRET)
if is_placeholder "$WX_APPID" || is_placeholder "$WX_SECRET"; then
  warn "WECHAT_APPID / WECHAT_APPSECRET 尚未填入正式微信小程序凭据（消费者无法走微信正式登录）"
elif [[ ! "$WX_APPID" =~ ^wx[0-9a-f]{16}$ ]]; then
  fail "WECHAT_APPID 格式不正确（应为 wx + 16 位十六进制，当前：${WX_APPID}）"
else
  pass "微信小程序登录凭据格式校验通过（${WX_APPID}）"
fi

# 8. WeChat Pay v3
PAY_ENABLED=$(get_env WECHAT_PAY_ENABLED | tr '[:upper:]' '[:lower:]')
ENV_DIR=$(cd "$(dirname "$ENV_FILE")" && pwd)
KEYS_DIR_RAW=$(get_env PROD_KEYS_DIR)
KEYS_DIR="${KEYS_DIR_RAW:-../backend/.private/prod-keys}"
if [[ "$KEYS_DIR" != /* ]]; then
  KEYS_DIR="$ENV_DIR/$KEYS_DIR"
fi

if [[ "$PAY_ENABLED" == "true" || "$PAY_ENABLED" == "1" ]]; then
  MCHID=$(get_env WECHAT_PAY_MCHID)
  SERIAL=$(get_env WECHAT_PAY_MERCHANT_SERIAL)
  APIV3=$(get_env WECHAT_PAY_APIV3_KEY)
  PUB_ID=$(get_env WECHAT_PAY_PUBLIC_KEY_ID)
  NOTIFY=$(get_env WECHAT_PAY_NOTIFY_URL)
  REFUND_NOTIFY=$(get_env WECHAT_PAY_REFUND_NOTIFY_URL)
  [[ -n "$MCHID" && -n "$SERIAL" && -n "$PUB_ID" ]] && pass "微信支付商户号与证书序号已配置" || fail "WECHAT_PAY_ENABLED=true 但缺少 MCHID / MERCHANT_SERIAL / PUBLIC_KEY_ID"
  [[ "${#APIV3}" -eq 32 ]] && pass "WECHAT_PAY_APIV3_KEY 长度正确（32 字节）" || fail "WECHAT_PAY_APIV3_KEY 必须为 32 字节（当前：${#APIV3}）"
  [[ "$NOTIFY" == https://*/api/v1/payments/wechat/notify ]] && pass "支付回调地址合法：$NOTIFY" || fail "WECHAT_PAY_NOTIFY_URL 必须为 https://<域名>/api/v1/payments/wechat/notify"
  [[ "$REFUND_NOTIFY" == https://*/api/v1/payments/wechat/refund-notify ]] && pass "退款回调地址合法：$REFUND_NOTIFY" || fail "WECHAT_PAY_REFUND_NOTIFY_URL 必须为 https://<域名>/api/v1/payments/wechat/refund-notify"
  if [[ -f "$KEYS_DIR/apiclient_key.pem" && -f "$KEYS_DIR/wechatpay_public_key.pem" ]]; then
    pass "微信支付 PEM 密钥文件存在于 $KEYS_DIR"
  else
    fail "缺少微信支付密钥文件：请在 $KEYS_DIR 放置 apiclient_key.pem 和 wechatpay_public_key.pem"
  fi
else
  warn "WECHAT_PAY_ENABLED=false（微信支付暂未开启，属安全默认 Fail-Closed；申请通过后再开启）"
fi

# 9. Live streaming
LIVE_HLS=$(get_env LIVE_HLS_PUBLIC_BASE)
if is_placeholder "$LIVE_HLS"; then
  warn "LIVE_HLS_PUBLIC_BASE 仍为占位符，请在上线前配置云直播拉流域名或启用 --profile self-hosted-live"
else
  pass "直播拉流入口：$LIVE_HLS"
fi

LIVE_SECRET=$(get_env LIVE_MEDIA_WEBHOOK_SECRET)
if is_placeholder "$LIVE_SECRET" || [[ ! "$LIVE_SECRET" =~ ^[A-Za-z0-9_-]{24,128}$ ]]; then
  fail "LIVE_MEDIA_WEBHOOK_SECRET 未配置或不符合安全格式（须为 24~128 位字母/数字/_/-，请用 openssl rand -hex 24 生成）"
else
  pass "LIVE_MEDIA_WEBHOOK_SECRET 强度与 URL 安全字符校验通过（${#LIVE_SECRET} 字符）"
fi

# 10. Optional Live HTTPS checks
if [[ "$LIVE_MODE" == "1" ]]; then
  echo "------------------------------------------------------------"
  echo " 执行上线后公网 HTTPS 探活与安全隔离核验..."
  echo "------------------------------------------------------------"

  SHOP_ORIGIN="https://${SHOP_DOMAIN}"
  ADMIN_ORIGIN="https://${ADMIN_DOMAIN}"

  if curl -fsS --max-time 8 "${SHOP_ORIGIN}/health/dependencies" | grep -q '"postgres":"ok"'; then
    pass "${SHOP_ORIGIN}/health/dependencies 健康（PostgreSQL + Redis 正常）"
  else
    fail "${SHOP_ORIGIN}/health/dependencies 探测失败"
  fi

  if curl -fsS --max-time 8 "${SHOP_ORIGIN}/api/v1/storefront/home-config" | grep -q '"hot_searches"'; then
    pass "${SHOP_ORIGIN}/api/v1/storefront/home-config 公开首页 CMS 接口正常"
  else
    fail "${SHOP_ORIGIN}/api/v1/storefront/home-config 响应异常"
  fi

  for blocked in "/api/v1/platform/readiness" "/api/v1/merchant/me" "/docs" "/openapi.json"; do
    code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 8 "${SHOP_ORIGIN}${blocked}" || echo "000")
    if [[ "$code" == "403" ]]; then
      pass "消费端域名隔离生效：${SHOP_ORIGIN}${blocked} -> HTTP 403"
    else
      fail "消费端域名隔离异常：${SHOP_ORIGIN}${blocked} 返回 HTTP $code（预期 403）"
    fi
  done

  admin_code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 8 "${ADMIN_ORIGIN}/platform-storefront" || echo "000")
  if [[ "$admin_code" == "200" ]]; then
    pass "管理端入口正常：${ADMIN_ORIGIN}/platform-storefront -> HTTP 200"
  else
    fail "管理端入口异常：${ADMIN_ORIGIN}/platform-storefront -> HTTP $admin_code"
  fi

  if [[ "$PAY_ENABLED" == "true" || "$PAY_ENABLED" == "1" ]]; then
    pay_code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 8 "${SHOP_ORIGIN}/api/v1/payments/wechat/notify" || echo "000")
    if [[ "$pay_code" == "405" ]]; then
      pass "微信支付回调路由公网可达（GET 返回 405 Method Not Allowed，仅接受 POST）"
    else
      fail "微信支付回调路由返回 HTTP $pay_code（预期 405）"
    fi
  fi
fi

echo "============================================================"
echo " 预检汇总：失败 $FAILURES 项 · 警告 $WARNINGS 项"
echo "============================================================"
if [[ "$FAILURES" -gt 0 ]]; then
  exit 1
fi
exit 0
