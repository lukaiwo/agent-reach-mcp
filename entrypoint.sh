#!/usr/bin/env bash
# 首次启动自动执行 agent-reach setup（安装默认渠道依赖到 $HOME/.agent-reach/tools）
set -e

if [ "${AR_AUTO_SETUP:-1}" = "1" ] && [ ! -f "${HOME}/.agent-reach/state.json" ]; then
  echo "[entrypoint] first run: agent-reach setup (installing default channel tools)..." >&2
  agent-reach setup > /tmp/agent-reach-setup.log 2>&1 || cat /tmp/agent-reach-setup.log >&2
fi

exec "$@"
