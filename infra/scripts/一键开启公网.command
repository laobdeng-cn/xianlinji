#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
"$SCRIPT_DIR/public-preview.sh" start
echo ""
read -r -p "公网已在后台保持运行，按回车键关闭此窗口..." _
