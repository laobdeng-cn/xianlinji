#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [[ "$#" != 2 ]]; then
  printf '%s\n' "Usage: $0 https://pilot.example.cn wx0123456789abcdef" >&2
  exit 2
fi
origin="$(python3 - "$1" "$2" <<'PY'
import re
import sys

origin, appid = sys.argv[1:]
if not re.fullmatch(r"https://(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}/?", origin) or not re.fullmatch(r"wx[0-9a-f]{16}", appid):
    sys.exit("使用 HTTPS 服务根地址及真实小程序 AppID。")
print(origin.rstrip("/"))
PY
)"
cd "$root/apps/miniapp"
out_parent="$PWD/dist"
mkdir -p "$out_parent"
out="$(mktemp -d "$out_parent/wechat-shop-trial.XXXXXXXX")"
complete=0
trap 'if [[ "$complete" == 0 ]]; then rm -rf -- "$out"; fi' EXIT
VITE_API_BASE_URL="$origin" VITE_STOREFRONT_PREVIEW=0 VITE_STOREFRONT_TEST_LOGIN=0 \
  npm run build:mp-weixin -- --outDir "$out"
python3 - "$out" "$2" "$origin" <<'PY'
from pathlib import Path
import json
import sys

output, appid, origin = Path(sys.argv[1]), *sys.argv[2:]
config = output / "project.config.json"
data = json.loads(config.read_text())
assert (output / "app.json").is_file()
assert any(origin in path.read_text() for path in output.rglob("*.js")), "Candidate build is missing the HTTPS target"
data["appid"] = appid
data.setdefault("setting", {}).update(urlCheck=True, minified=True, bigPackageSizeSupport=False)
config.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
PY
python3 "$root/backend/scripts/p0_environment_baseline.py" record-miniapp "$out" --api-origin "$origin"
complete=1
printf '%s\n' "$out"
