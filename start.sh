#!/usr/bin/env bash
# agent-reach-mcp 一键脚本：容器构建 / 启停 / 日志 / 健康检查 / 冒烟测试
set -Eeuo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

IMAGE_NAME="${IMAGE_NAME:-agent-reach-mcp:latest}"
CONTAINER_NAME="${CONTAINER_NAME:-agent-reach-mcp}"
HOST_PORT="${HOST_PORT:-18390}"
CONTAINER_PORT="${CONTAINER_PORT:-18390}"
DATA_DIR="${DATA_DIR:-$SCRIPT_DIR/d}"
AR_VERSION="${AR_VERSION:-1.6.3}"
GH_MIRROR="${GH_MIRROR:-}"
BASE_URL="http://127.0.0.1:${HOST_PORT}"

# 当前用户能直接用 docker 就用，否则自动退到 sudo
docker_cmd() { if docker info >/dev/null 2>&1; then docker "$@"; else sudo docker "$@"; fi; }

build() {
  echo "[build] $IMAGE_NAME (agent-reach v${AR_VERSION}) ..."
  docker_cmd build \
    --build-arg "AR_VERSION=${AR_VERSION}" \
    --build-arg "GH_MIRROR=${GH_MIRROR}" \
    -t "$IMAGE_NAME" "$SCRIPT_DIR"
}

start() {
  mkdir -p "$DATA_DIR"
  if docker_cmd container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
    if [[ "$(docker_cmd inspect -f '{{.State.Running}}' "$CONTAINER_NAME")" == "true" ]]; then
      echo "already running: ${BASE_URL}/health  (MCP: ${BASE_URL}/mcp)"
      return 0
    fi
    docker_cmd rm "$CONTAINER_NAME" >/dev/null
  fi
  docker_cmd image inspect "$IMAGE_NAME" >/dev/null 2>&1 || build
  docker_cmd run -d --name "$CONTAINER_NAME" --restart unless-stopped \
    -p "${HOST_PORT}:${CONTAINER_PORT}" \
    -e HOME=/data -e XDG_CACHE_HOME=/data/.cache -e AR_PORT="${CONTAINER_PORT}" \
    -v "$DATA_DIR:/data" "$IMAGE_NAME" >/dev/null
  echo "started: ${BASE_URL}/health  (MCP: ${BASE_URL}/mcp)"
}

stop() {
  if docker_cmd container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
    docker_cmd stop "$CONTAINER_NAME" >/dev/null && docker_cmd rm "$CONTAINER_NAME" >/dev/null
    echo "stopped and removed (data kept in $DATA_DIR)"
  else
    echo "not deployed"
  fi
}

status() {
  if docker_cmd container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
    docker_cmd ps -a --filter "name=^${CONTAINER_NAME}$" --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
  else
    echo "not deployed"
  fi
}

health() {
  curl -sS -m 15 "${BASE_URL}/health"
  echo
}

setup() {
  echo "[setup] installing default channel tools into ${DATA_DIR}/.agent-reach/tools ..."
  docker_cmd exec "$CONTAINER_NAME" agent-reach setup
  echo
  docker_cmd exec "$CONTAINER_NAME" agent-reach doctor --text
}

logs() { docker_cmd logs --tail "${1:-80}" "$CONTAINER_NAME"; }
shell() { docker_cmd exec -it "$CONTAINER_NAME" bash; }

test_cmd() {
  echo "== GET /health"
  health
  echo "== GET /api/channels"
  curl -sS -m 30 "${BASE_URL}/api/channels" \
    | python3 -c "import sys,json;d=json.load(sys.stdin);print('ok=',d.get('ok'),'channels=',[c['name'] for c in d.get('channels',[])])"
  echo "== POST /api/call (github search)"
  curl -sS -m 60 -X POST "${BASE_URL}/api/call" -H 'Content-Type: application/json' \
    -d '{"channel":"github","action":"search","args":["agent-reach","--limit","2"]}' | head -c 600; echo
  echo "== POST /mcp (initialize)"
  curl -sS -m 30 -X POST "${BASE_URL}/mcp" \
    -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
    -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"start.sh-test","version":"1.0"}}}' | head -c 400; echo
}

case "${1:-start}" in
  start) start ;;
  build) build ;;
  stop) stop ;;
  restart) stop || true; start ;;
  status) status ;;
  logs) logs "${2:-80}" ;;
  health) health ;;
  setup) setup ;;
  test) test_cmd ;;
  shell) shell ;;
  *) echo "usage: $0 {start|build|stop|restart|status|logs|health|setup|test|shell}" >&2; exit 2 ;;
esac
