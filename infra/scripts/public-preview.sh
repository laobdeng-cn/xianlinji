#!/usr/bin/env bash
set -euo pipefail

# Ensure Homebrew & common tools are in PATH (important when launched via Finder .command)
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH:-}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
INFRA_DIR="$REPO_ROOT/infra"
MINIAPP_DIR="$REPO_ROOT/apps/miniapp"
H5_DIST_DIR="$MINIAPP_DIR/dist/build/h5"
NGINX_CONF="$INFRA_DIR/mobile-preview-nginx.conf"
LOCAL_ENV_FILE="$INFRA_DIR/.env.public-preview"

STATE_DIR="/tmp/xianlinji-public-preview"
PID_FILE="$STATE_DIR/cpolar.pid"
LOG_FILE="$STATE_DIR/cpolar.log"
URL_FILE="$STATE_DIR/public-url.txt"

PROJECT_NAME="xianlinji-storefront-review"
NETWORK_NAME="${PROJECT_NAME}_edge"
GATEWAY_CONTAINER="xianlinji-lan-preview"
API_CONTAINER="${PROJECT_NAME}-api-1"
WEB_CONTAINER="${PROJECT_NAME}-web-1"
MEDIAMTX_CONTAINER="${PROJECT_NAME}-mediamtx-1"

PILOT_PORT="${PILOT_PORT:-18083}"
GATEWAY_PORT="${GATEWAY_PORT:-18088}"
CPOLAR_REGION="${CPOLAR_REGION:-cn_top}"
CPOLAR_INSPECT_ADDR="${CPOLAR_INSPECT_ADDR:-127.0.0.1:4040}"

mkdir -p "$STATE_DIR"

# Load optional local overrides (gitignored via .env.*)
if [ -f "$LOCAL_ENV_FILE" ]; then
  # shellcheck disable=SC1090
  source "$LOCAL_ENV_FILE"
fi

info()  { printf '\033[36m[INFO]\033[0m %s\n' "$*"; }
ok()    { printf '\033[32m[OK]\033[0m   %s\n' "$*"; }
warn()  { printf '\033[33m[WARN]\033[0m %s\n' "$*"; }
error() { printf '\033[31m[ERR]\033[0m  %s\n' "$*" >&2; }

detect_lan_ip() {
  local ip=""
  if command -v ipconfig >/dev/null 2>&1; then
    ip="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
  fi
  if [ -z "$ip" ]; then
    ip="127.0.0.1"
  fi
  printf '%s' "$ip"
}

check_prereqs() {
  if ! command -v docker >/dev/null 2>&1; then
    error "未找到 docker，请先安装并启动 Docker Desktop。"
    exit 1
  fi
  if ! docker info >/dev/null 2>&1; then
    error "Docker 守护进程未启动，请先打开 Docker Desktop 后重试。"
    exit 1
  fi
  if ! command -v cpolar >/dev/null 2>&1; then
    error "未找到 cpolar，请先安装：brew install cpolar/tap/cpolar"
    exit 1
  fi
  if ! command -v curl >/dev/null 2>&1; then
    error "未找到 curl。"
    exit 1
  fi
}

container_running() {
  [ "$(docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null || true)" = "true" ]
}

read_api_passcode() {
  (docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$API_CONTAINER" 2>/dev/null || true) \
    | awk -F= '$1=="XIANLINJI_STOREFRONT_PREVIEW_PASSCODE" {print $2; exit}'
}

generate_passcode() {
  local raw
  raw="$(LC_ALL=C dd if=/dev/urandom bs=128 count=1 2>/dev/null | tr -dc 'a-z0-9' || true)"
  printf '%s' "${raw:0:10}"
}

ensure_backend_stack() {
  local lan_ip="$1"
  if container_running "$WEB_CONTAINER" && container_running "$API_CONTAINER" && container_running "$MEDIAMTX_CONTAINER"; then
    local dep_code
    dep_code="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${PILOT_PORT}/health/dependencies" || true)"
    if [ "$dep_code" = "200" ]; then
      ok "本地后端与流媒体容器运行正常 (127.0.0.1:${PILOT_PORT})"
      return 0
    fi
  fi

  info "正在启动本地后端、数据库与流媒体容器 (${PROJECT_NAME})..."
  local passcode="${PREVIEW_PASSCODE:-}"
  if [ -z "$passcode" ]; then
    passcode="$(read_api_passcode || true)"
  fi
  if [ -z "$passcode" ]; then
    passcode="$(generate_passcode)"
    printf 'PREVIEW_PASSCODE=%s\n' "$passcode" >"$LOCAL_ENV_FILE"
    chmod 600 "$LOCAL_ENV_FILE"
    info "已生成临时消费者预览口令并保存在 infra/.env.public-preview"
  fi

  PREVIEW_PASSCODE="$passcode" LAN_HOST_IP="$lan_ip" PILOT_PORT="$PILOT_PORT" \
    docker compose -p "$PROJECT_NAME" \
      -f "$INFRA_DIR/compose.wechat-shop-preprod.yaml" \
      -f "$INFRA_DIR/compose.storefront-review.yaml" \
      -f "$INFRA_DIR/compose.public-preview.yaml" \
      up -d

  info "等待后端依赖就绪..."
  local i code
  for i in $(seq 1 45); do
    code="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${PILOT_PORT}/health/dependencies" || true)"
    if [ "$code" = "200" ]; then
      ok "后端与依赖已就绪 (127.0.0.1:${PILOT_PORT})"
      return 0
    fi
    sleep 1
  done

  error "后端未在预期时间内就绪，请运行 docker compose -p ${PROJECT_NAME} logs api 查看日志。"
  exit 1
}

ensure_h5_dist() {
  local force_rebuild="${1:-0}"
  if [ "$force_rebuild" = "1" ] || [ ! -f "$H5_DIST_DIR/index.html" ]; then
    info "正在构建 H5 前端产物 (VITE_STOREFRONT_PREVIEW=1)..."
    (
      cd "$MINIAPP_DIR"
      VITE_STOREFRONT_PREVIEW=1 VITE_STOREFRONT_TEST_LOGIN=1 npm run build:h5
    )
    ok "H5 前端构建完成"
  else
    ok "已检测到现成 H5 构建产物 (如需重新编译请加 --rebuild)"
  fi
}

ensure_gateway_nginx() {
  local expected_conf="$NGINX_CONF"
  local current_conf=""
  if docker inspect "$GATEWAY_CONTAINER" >/dev/null 2>&1; then
    current_conf="$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/etc/nginx/conf.d/default.conf"}}{{.Source}}{{end}}{{end}}' "$GATEWAY_CONTAINER" 2>/dev/null || true)"
  fi

  if container_running "$GATEWAY_CONTAINER" && [ "$current_conf" = "$expected_conf" ]; then
    docker exec "$GATEWAY_CONTAINER" nginx -s reload >/dev/null 2>&1 || true
    ok "公网预览网关已就绪 (0.0.0.0:${GATEWAY_PORT})"
    return 0
  fi

  info "正在启动公网预览安全网关 (${GATEWAY_CONTAINER} -> :${GATEWAY_PORT})..."
  docker rm -f "$GATEWAY_CONTAINER" >/dev/null 2>&1 || true
  docker run -d \
    --name "$GATEWAY_CONTAINER" \
    --restart unless-stopped \
    --network "$NETWORK_NAME" \
    -p "0.0.0.0:${GATEWAY_PORT}:80" \
    -v "${NGINX_CONF}:/etc/nginx/conf.d/default.conf:ro" \
    -v "${H5_DIST_DIR}:/usr/share/nginx/html:ro" \
    nginx:alpine >/dev/null

  local i code
  for i in $(seq 1 15); do
    code="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${GATEWAY_PORT}/" || true)"
    if [ "$code" = "200" ]; then
      ok "公网预览网关启动成功 (0.0.0.0:${GATEWAY_PORT})"
      return 0
    fi
    sleep 1
  done

  error "公网预览网关未就绪，请检查 docker logs ${GATEWAY_CONTAINER}"
  exit 1
}

stop_cpolar() {
  if [ -f "$PID_FILE" ]; then
    local pid
    pid="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      sleep 1
      kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$PID_FILE"
  fi

  # Also clean up any stray cpolar processes targeting the same gateway port
  local p
  for p in $(pgrep -f "cpolar http ${GATEWAY_PORT}" 2>/dev/null || true); do
    if [ "$p" != "$$" ] && kill -0 "$p" 2>/dev/null; then
      kill "$p" 2>/dev/null || true
      sleep 1
      kill -9 "$p" 2>/dev/null || true
    fi
  done

  rm -f "$URL_FILE"
}

extract_cpolar_https_url() {
  local log="$1"
  [ -f "$log" ] || return 0
  (grep -Eo 'Tunnel established at https://[A-Za-z0-9._-]+' "$log" 2>/dev/null || true) \
    | tail -n 1 \
    | awk '{print $NF}'
}

detect_active_live_session() {
  local raw
  raw="$(curl -s --max-time 5 "http://127.0.0.1:${GATEWAY_PORT}/api/v1/live/sessions" || true)"
  if [ -z "$raw" ]; then
    return 0
  fi
  if command -v python3 >/dev/null 2>&1; then
    printf '%s' "$raw" | python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
    items = data.get("items") or []
    for item in items:
        if item.get("status") == "live" and item.get("id"):
            print(item["id"])
            raise SystemExit(0)
    if items and items[0].get("id"):
        print(items[0]["id"])
except Exception:
    pass
' 2>/dev/null || true
  fi
}

print_summary() {
  local public_url="$1"
  local lan_ip="$2"
  local live_id="$3"
  local passcode="$4"

  echo ""
  echo "============================================================"
  echo "  自戎贡耕 · 公网预览已就绪（国内免代理直连）"
  echo "============================================================"
  echo "  公网商城首页 : ${public_url}/"
  if [ -n "$live_id" ]; then
    echo "  公网直播直达 : ${public_url}/#/pages/live/detail?id=${live_id}"
  fi
  if [ -n "$passcode" ]; then
    echo "  临时测试口令 : ${passcode}"
  else
    echo "  临时测试口令 : (未配置，可直接在页面查看或设置 PREVIEW_PASSCODE)"
  fi
  echo "------------------------------------------------------------"
  echo "  局域网预览   : http://${lan_ip}:${GATEWAY_PORT}/"
  echo "  本地商家/平台: http://127.0.0.1:${PILOT_PORT}/"
  echo "  隧道运行日志 : ${LOG_FILE}"
  echo "------------------------------------------------------------"
  echo "  提示：建议关闭 Mac 与手机 VPN；OBS 点「开始直播」即可公网拉流。"
  echo "  关闭公网命令：./infra/scripts/public-preview.sh stop"
  echo "============================================================"
  echo ""
}

cmd_start() {
  local force_rebuild="${1:-0}"
  check_prereqs

  local lan_ip
  lan_ip="$(detect_lan_ip)"

  ensure_backend_stack "$lan_ip"
  ensure_h5_dist "$force_rebuild"
  ensure_gateway_nginx

  info "正在重启 cpolar 国内公网隧道 (region=${CPOLAR_REGION})..."
  stop_cpolar
  : >"$LOG_FILE"

  nohup cpolar http "$GATEWAY_PORT" \
    -region="$CPOLAR_REGION" \
    -inspect-addr="$CPOLAR_INSPECT_ADDR" \
    -log=stdout \
    -log-level=INFO \
    </dev/null >>"$LOG_FILE" 2>&1 &
  local cpid=$!
  printf '%s\n' "$cpid" >"$PID_FILE"

  local i public_url=""
  for i in $(seq 1 30); do
    if ! kill -0 "$cpid" 2>/dev/null; then
      error "cpolar 进程意外退出，请查看日志：${LOG_FILE}"
      tail -n 30 "$LOG_FILE" >&2 || true
      exit 1
    fi
    public_url="$(extract_cpolar_https_url "$LOG_FILE")"
    if [ -n "$public_url" ]; then
      break
    fi
    sleep 1
  done

  if [ -z "$public_url" ]; then
    error "等待 cpolar 分配公网地址超时，请检查网络或关闭 VPN 后重试。日志：${LOG_FILE}"
    tail -n 30 "$LOG_FILE" >&2 || true
    exit 1
  fi

  printf '%s\n' "$public_url" >"$URL_FILE"
  ok "cpolar 隧道已建立：${public_url}"

  # Verify public endpoint & admin security boundary (retry briefly while edge route warms up)
  local html_code="" admin_code="" try
  for try in 1 2 3; do
    html_code="$(curl -s --max-time 10 -o /dev/null -w '%{http_code}' "${public_url}/" || true)"
    if [ "$html_code" = "200" ]; then
      break
    fi
    sleep 1
  done
  admin_code="$(curl -s --max-time 10 -o /dev/null -w '%{http_code}' "${public_url}/api/v1/merchant/me" || true)"
  if [ "$html_code" = "200" ]; then
    ok "公网首页探活通过 (HTTP 200)"
  else
    warn "公网首页返回 HTTP ${html_code:-ERR}，如刚建立隧道请稍等 2 秒刷新"
  fi
  if [ "$admin_code" = "403" ]; then
    ok "安全边界校验通过（公网后台接口返回 HTTP 403）"
  else
    warn "安全边界异常：/api/v1/merchant/me 返回 HTTP ${admin_code:-ERR}"
  fi

  local live_id passcode
  live_id="$(detect_active_live_session || true)"
  passcode="$(read_api_passcode || true)"

  print_summary "$public_url" "$lan_ip" "$live_id" "$passcode"
}

cmd_status() {
  local pid="" public_url="" running=0
  if [ -f "$PID_FILE" ]; then
    pid="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      running=1
    fi
  fi
  if [ "$running" -eq 0 ]; then
    pid="$((pgrep -f "cpolar http ${GATEWAY_PORT}" 2>/dev/null || true) | head -n 1)"
    if [ -n "$pid" ]; then
      running=1
    fi
  fi

  if [ "$running" -eq 1 ]; then
    public_url="$(cat "$URL_FILE" 2>/dev/null || extract_cpolar_https_url "$LOG_FILE" || true)"
    ok "公网隧道运行中 (PID=${pid})"
    if [ -n "$public_url" ]; then
      local lan_ip live_id passcode
      lan_ip="$(detect_lan_ip)"
      live_id="$(detect_active_live_session || true)"
      passcode="$(read_api_passcode || true)"
      print_summary "$public_url" "$lan_ip" "$live_id" "$passcode"
    else
      warn "未从状态文件读取到 URL，可查看日志：${LOG_FILE}"
    fi
  else
    warn "公网隧道当前未运行。运行以下命令一键开启："
    echo "  ./infra/scripts/public-preview.sh"
  fi
}

cmd_stop() {
  local stop_all="${1:-0}"
  stop_cpolar
  ok "已关闭公网隧道 (cpolar)"
  if [ "$stop_all" = "1" ]; then
    docker rm -f "$GATEWAY_CONTAINER" >/dev/null 2>&1 || true
    ok "已停止本地预览网关 (${GATEWAY_CONTAINER})"
  else
    info "本地 Docker 服务保持运行；如需连同预览网关一起停止可加 --all"
  fi
}

cmd_logs() {
  if [ ! -f "$LOG_FILE" ]; then
    warn "暂无日志文件：${LOG_FILE}"
    exit 0
  fi
  tail -n 60 -f "$LOG_FILE"
}

usage() {
  cat <<EOF
用法: $0 [start|restart|status|stop|logs] [--rebuild] [--all]

命令:
  start     一键启动/刷新公网预览（默认）
  restart   重新建立公网隧道（换新链接）
  status    查看当前公网地址、直播直达链接与临时口令
  stop      关闭公网隧道（加 --all 同时停止本地 18088 预览网关）
  logs      实时查看 cpolar 隧道日志

选项:
  --rebuild 启动前重新执行 H5 前端打包（修改前端代码后使用）
  --all     配合 stop 使用，同时停止 ${GATEWAY_CONTAINER} 容器
EOF
}

ACTION="start"
FORCE_REBUILD=0
STOP_ALL=0

for arg in "$@"; do
  case "$arg" in
    start|restart|status|stop|logs)
      ACTION="$arg"
      ;;
    --rebuild)
      FORCE_REBUILD=1
      ;;
    --all)
      STOP_ALL=1
      ;;
    -h|--help|help)
      usage
      exit 0
      ;;
    *)
      error "未知参数: $arg"
      usage
      exit 1
      ;;
  esac
done

case "$ACTION" in
  start|restart)
    cmd_start "$FORCE_REBUILD"
    ;;
  status)
    cmd_status
    ;;
  stop)
    cmd_stop "$STOP_ALL"
    ;;
  logs)
    cmd_logs
    ;;
esac
