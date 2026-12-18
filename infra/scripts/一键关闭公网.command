#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
"$SCRIPT_DIR/public-preview.sh" stop
echo ""
read -r -p "公网已关闭，按回车键关闭此窗口..." _
