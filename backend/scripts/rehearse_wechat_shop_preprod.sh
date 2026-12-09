#!/usr/bin/env bash
set -euo pipefail
umask 077

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
run_id="$(python3 -c 'from uuid import uuid4; print(uuid4().hex[:10])')"
work_dir="$(mktemp -d "${TMPDIR:-/tmp}/xianlinji-pilot.XXXXXXXX")"
project="xianlinji-wechat-shop-drill-$run_id"
baseline="drill-baseline-$run_id"
candidate="drill-candidate-$run_id"
restore_db="pilot_restore_$run_id"

export PILOT_RELEASE="$baseline"
export PILOT_DB=pilot
export PILOT_CACHE=0
export PILOT_PORT=0
export PILOT_SYNC_POLL=2
export PILOT_HOLD_ORDERS=1

compose() {
  docker compose --project-name "$project" --env-file /dev/null -f "$root/infra/compose.wechat-shop-preprod.yaml" "$@"
}

cleanup() {
  result=$?
  trap - EXIT
  set +e
  if (( result != 0 )); then
    compose ps -a >&2
    compose logs --tail 25 api web migrate seed sync alerts >&2
  fi
  compose down --volumes --remove-orphans
  teardown=$?
  docker image rm \
    "xianlinji-wechat-shop-preprod-api:$baseline" "xianlinji-wechat-shop-preprod-web:$baseline" \
    "xianlinji-wechat-shop-preprod-api:$candidate" "xianlinji-wechat-shop-preprod-web:$candidate" >/dev/null 2>&1
  rm -rf -- "$work_dir"
  if (( result == 0 && teardown != 0 )); then
    result=$teardown
  fi
  exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

fixture() { compose exec -T api python -m app.scripts.wechat_shop_preprod "$@"; }
start_stack() { compose up -d --no-build --wait --wait-timeout 120 api web sync alerts; }

state_matches() {
  python3 -c '
import json
import sys

state = json.load(sys.stdin)
first = "190300000000040001"
second = "190300000000040002"
alerts = state["worker_alerts"]
expected = sys.argv[2]
conditions = {
    "first-page": state["order_ids"] == [first] and state["cursor"] == "pilot-page-two"
    and state["checkpoint"] is None and "open" not in alerts.values(),
    "worker-alert": any(alert_id not in expected.split() and status == "open" for alert_id, status in alerts.items()),
    "resumed": state["order_ids"] == [first, second] and state["cursor"] is None
    and bool(state["checkpoint"]) and alerts.get(expected) == "recovered"
    and "open" not in alerts.values() and state["published_periods"] >= 1,
    "candidate-marker": state["marker"] == "候选版发布演练标记",
}
sys.exit(0 if conditions[sys.argv[1]] else 1)
' "$1" "${2:-}"
}

await_state() {
  local condition="$1" deadline=$((SECONDS + 100)) state=""
  shift
  while (( SECONDS < deadline )); do
    state="$(fixture probe)"
    if state_matches "$condition" "$@" <<<"$state"; then
      printf '%s\n' "$state"
      return 0
    fi
    sleep 2
  done
  printf 'Timed out waiting for %s\n%s\n' "$condition" "$state" >&2
  return 1
}

check_release() {
  local base_url
  base_url="http://$(compose port web 80)"
  curl --fail --silent --show-error --max-time 8 "$base_url/health/preprod" |
    python3 -c '
import json
import sys

state = json.load(sys.stdin)
assert state["release"] == sys.argv[1], state
assert state["database"] == sys.argv[2], state
assert state["schema"], state
print(json.dumps(state, ensure_ascii=False))
' "$PILOT_RELEASE" "$PILOT_DB"
  curl --fail --silent --show-error --max-time 8 "$base_url/release.json" |
    python3 -c 'import json, sys; assert json.load(sys.stdin)["release"] == sys.argv[1]' "$PILOT_RELEASE"
  fixture smoke
}

echo "Starting isolated baseline $baseline"
compose build api web
start_stack
check_release
before_stop="$(await_state first-page)"
printf '%s\n' "$before_stop"
existing_alert_ids="$(python3 -c 'import json, sys; print(*json.load(sys.stdin)["worker_alerts"])' <<<"$before_stop")"

echo "Stopping synchronization after page one"
compose stop sync
test -z "$(compose ps --status running -q sync)"
fixture expire-heartbeats
interrupted="$(await_state worker-alert "$existing_alert_ids")"
printf '%s\n' "$interrupted"
incident_id="$(python3 -c '
import json
import sys

alerts = json.load(sys.stdin)["worker_alerts"]
known_ids = sys.argv[1].split()
print(next(alert_id for alert_id, status in alerts.items() if status == "open" and alert_id not in known_ids))
' "$existing_alert_ids" <<<"$interrupted")"
fixture release-gate
compose up -d --no-build --no-deps sync
await_state resumed "$incident_id"

echo "Archiving baseline after both orders and the settlement period have synchronized"
compose stop alerts sync
fixture probe > "$work_dir/baseline.json"
compose exec -T postgres pg_dump -U pilot -d pilot --format=custom --no-owner > "$work_dir/baseline.dump"
compose exec -T postgres pg_restore --list < "$work_dir/baseline.dump" > /dev/null

echo "Deploying candidate $candidate"
export PILOT_RELEASE="$candidate"
export PILOT_HOLD_ORDERS=0
compose build api web
start_stack
check_release
fixture mark
await_state candidate-marker

echo "Restoring the archive to $restore_db and redeploying $baseline"
compose stop web api sync alerts
compose exec -T postgres createdb -U pilot "$restore_db"
compose exec -T postgres pg_restore -U pilot --dbname="$restore_db" --single-transaction --exit-on-error --no-owner < "$work_dir/baseline.dump"
export PILOT_RELEASE="$baseline"
export PILOT_DB="$restore_db"
export PILOT_CACHE=1
start_stack
check_release
await_state resumed "$incident_id" > "$work_dir/restored.json"

python3 - "$work_dir/baseline.json" "$work_dir/restored.json" "$incident_id" <<'PY'
import json
import sys
from pathlib import Path

baseline, restored = (json.loads(Path(path).read_text()) for path in sys.argv[1:3])
for key in ("release", "schema", "order_ids", "cursor", "published_periods", "marker"):
    assert restored[key] == baseline[key], (key, baseline[key], restored[key])
assert restored["checkpoint"] >= baseline["checkpoint"], restored
assert restored["database"] != baseline["database"], restored
assert len(restored["order_ids"]) == 2, restored
for alert_id, status in baseline["worker_alerts"].items():
    assert restored["worker_alerts"].get(alert_id) == status, (alert_id, restored)
assert restored["worker_alerts"][sys.argv[3]] == "recovered", restored
assert restored["published_periods"] >= 1, restored
print(json.dumps(restored, ensure_ascii=False))
PY

test "$(compose exec -T postgres psql -U pilot -d pilot -At \
  -c "SELECT description FROM stores WHERE id = '10000000-0000-4000-8000-000000000001'")" = '候选版发布演练标记'
echo "Rehearsal passed. The isolated candidate database retained its marker."
