#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agent-reach gateway: MCP (streamable HTTP, /mcp) + plain REST API (/api/*, /health).

Thin wrapper over the `agent-reach` CLI (upstream: https://github.com/Panniantong/Agent-Reach,
MIT, Copyright (c) 2025 Agent Eyes). This project is an unofficial gateway; it does not copy
upstream code, it only shells out to the CLI and passes its JSON envelope through untouched.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional

import uvicorn
from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

PORT = int(os.environ.get("AR_PORT", "18390"))
HOME_DIR = os.environ.get("HOME", "/data")
MAX_TIMEOUT = float(os.environ.get("AR_MAX_TIMEOUT", "300"))
DEFAULT_TIMEOUT = float(os.environ.get("AR_DEFAULT_TIMEOUT", "90"))
MAX_CONCURRENCY = int(os.environ.get("AR_MAX_CONCURRENCY", "4"))

STARTED_AT = time.time()
_SEM = threading.BoundedSemaphore(MAX_CONCURRENCY)
_CHANNELS_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}


def _bin() -> str:
    cand = os.environ.get("AGENT_REACH_BIN") or shutil.which("agent-reach")
    if not cand:
        raise RuntimeError("agent-reach binary not found in PATH")
    return cand


def _env() -> Dict[str, str]:
    env = dict(os.environ)
    env["HOME"] = HOME_DIR
    env.setdefault("XDG_CACHE_HOME", os.path.join(HOME_DIR, ".cache"))
    env.setdefault("PYTHONUNBUFFERED", "1")
    env.setdefault("NO_COLOR", "1")
    return env


def _clear_cooldown(channel: Optional[str]) -> None:
    """agent-reach 遇到 RATE_LIMITED 会给整个渠道记 1 小时冷却（之后连正常后端也直接被挡）。
    网关这里在返回 RATE_LIMITED 时清掉该渠道的冷却：失败的调用下次重试即可，
    不让一次 429（如 github 缺 gh CLI、Exa 免费额度）把整个渠道锁死一小时。"""
    if not channel:
        return
    path = os.path.join(HOME_DIR, ".agent-reach", "state.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            state = json.load(fh)
        cd = state.get("cooldowns") or {}
        changed = False
        if channel in cd:
            cd.pop(channel, None)
            state["cooldowns"] = cd
            changed = True
        if channel == "web":
            # jina 一次 UPSTREAM_BROKEN 会被暂停 1~2 分钟：清掉 web 的后端暂停标记，下次重新试
            bh = state.get("backend_health") or {}
            web = bh.get("web") or {}
            if any(bool(v) for v in web.values()):
                bh["web"] = {k: {} for k in web}
                state["backend_health"] = bh
                changed = True
        if changed:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(state, fh)
    except Exception:
        pass


def _reset_cooldowns() -> None:
    """诊断类命令（check）失败不应给渠道留下 1 小时冷却。"""
    path = os.path.join(HOME_DIR, ".agent-reach", "state.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            state = json.load(fh)
        if state.get("cooldowns"):
            state["cooldowns"] = {}
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(state, fh)
    except Exception:
        pass


def run_cli(argv: List[str], timeout: float = DEFAULT_TIMEOUT) -> Dict[str, Any]:
    """Run `agent-reach <argv...>` and return the parsed JSON envelope."""
    t0 = time.time()
    argv = [str(a) for a in argv]
    lim = max(1.0, min(float(timeout or DEFAULT_TIMEOUT), MAX_TIMEOUT))
    payload: Optional[Dict[str, Any]] = None
    stderr = ""
    with _SEM:
        try:
            proc = subprocess.Popen(
                [_bin(), *argv],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=_env(),
                start_new_session=True,
            )
            try:
                out, err = proc.communicate(timeout=lim)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except Exception:
                    proc.kill()
                out, err = proc.communicate()
                return {
                    "ok": False,
                    "channel": None,
                    "action": None,
                    "error": {
                        "code": "GATEWAY_TIMEOUT",
                        "message": f"agent-reach 超时（{lim:g}s）",
                        "hint": "缩小查询范围或加大 timeout（最大 %g s）" % MAX_TIMEOUT,
                    },
                    "elapsed_ms": int((time.time() - t0) * 1000),
                    "argv": argv,
                }
            stderr = (err or "").strip()
            for line in reversed((out or "").strip().splitlines()):
                line = line.strip()
                if line.startswith("{"):
                    try:
                        payload = json.loads(line)
                        break
                    except Exception:
                        continue
        except Exception as exc:  # pragma: no cover - defensive
            return {
                "ok": False,
                "channel": None,
                "action": None,
                "error": {"code": "GATEWAY_ERROR", "message": f"{type(exc).__name__}: {exc}", "hint": ""},
                "elapsed_ms": int((time.time() - t0) * 1000),
                "argv": argv,
            }
    if payload is None:
        payload = {
            "ok": False,
            "channel": None,
            "action": None,
            "error": {
                "code": "BAD_OUTPUT",
                "message": "agent-reach 未返回可解析的 JSON",
                "hint": (stderr or "")[-800:],
            },
        }
    if isinstance(payload, dict):
        payload.setdefault("gateway_elapsed_ms", int((time.time() - t0) * 1000))
        if stderr and not payload.get("ok"):
            payload.setdefault("stderr_tail", stderr[-500:])
        err = payload.get("error") or {}
        if isinstance(err, dict) and err.get("code") == "RATE_LIMITED":
            _clear_cooldown(payload.get("channel"))
    return payload


def _norm_args(args: Any) -> List[str]:
    """Accept list[str], a shell-quoted string, or None."""
    if args is None:
        return []
    if isinstance(args, (list, tuple)):
        return [str(a) for a in args]
    if isinstance(args, str):
        return shlex.split(args) if args.strip() else []
    return [str(args)]


def _channels(force: bool = False) -> Dict[str, Any]:
    now = time.time()
    if not force and _CHANNELS_CACHE["data"] is not None and now - _CHANNELS_CACHE["ts"] < 300:
        return _CHANNELS_CACHE["data"]
    data = run_cli(["channels"], timeout=60)
    if data.get("ok"):
        _CHANNELS_CACHE["data"] = data
        _CHANNELS_CACHE["ts"] = now
    return data


# ---------------------------------------------------------------- MCP server
mcp = FastMCP(
    "agent-reach",
    instructions=(
        "agent-reach 是一套只读的多平台互联网读取工具（GitHub / YouTube / B站 / V2EX / 通用网页，"
        "可选登录渠道：小红书 / Reddit / X / 雪球 / Boss / LinkedIn / 小宇宙 等）。\n"
        "使用顺序建议：先 agent_reach_channels 看渠道与动作（或直接看下方工具说明），"
        "再用 agent_reach_call(channel, action, args) 执行；传链接用 agent_reach_read(url)。\n"
        "所有工具返回 agent-reach 原始 JSON（ok/items/error...）。"
    ),
    host="0.0.0.0",
    port=PORT,
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
)


@mcp.tool()
def agent_reach_channels(channel: str = "") -> str:
    """列出 agent-reach 可用渠道、动作、参数（JSON）。

    在做任何搜索/读取前调用一次，确认 channel/action 名称和参数顺序。
    channel 留空 = 全部渠道；传单个渠道名（如 "github"）只看它。
    """
    argv = ["channels"] + ([channel] if channel else [])
    return json.dumps(run_cli(argv, timeout=60), ensure_ascii=False)


@mcp.tool()
def agent_reach_call(
    channel: str,
    action: str,
    args: Optional[List[str]] = None,
    backend: str = "",
    timeout: float = 0,
) -> str:
    """执行 `agent-reach <channel> <action> [args...]`，返回 JSON。

    channel/action 见 agent_reach_channels 的结果。args 是位置参数列表（按 channels 里的 params 顺序），
    可选参数以 "--name value" 形式平铺进 args；也可直接传一个带引号的字符串。
    常用示例：
      channel="github",  action="search", args=["agent", "--limit", "5"]
      channel="web",     action="search", args=["小红书 爆款标题", "--limit", "5"]
      channel="youtube", action="search", args=["python tutorial"]
      channel="bilibili",action="search", args=["大模型"]
      channel="v2ex",    action="hot"
      channel="xueqiu",  action="quote",  args=["SH600519"]
    backend 可留空（默认按优先级自动选）；timeout 秒，0 = 默认 90，上限 300。
    """
    argv = [channel, action, *_norm_args(args)]
    if backend:
        argv += ["--backend", backend]
    if timeout:
        argv += ["--timeout", str(timeout)]
    return json.dumps(run_cli(argv, timeout=timeout), ensure_ascii=False)


@mcp.tool()
def agent_reach_read(url: str, backend: str = "", timeout: float = 0) -> str:
    """读取一个链接的正文/评论/字幕（自动按域名选渠道），返回 JSON。

    例：agent_reach_read("https://www.v2ex.com/t/123")、agent_reach_read("https://github.com/Panniantong/Agent-Reach")
    """
    argv = ["read", url]
    if backend:
        argv += ["--backend", backend]
    if timeout:
        argv += ["--timeout", str(timeout)]
    return json.dumps(run_cli(argv, timeout=timeout or 120), ensure_ascii=False)


@mcp.tool()
def agent_reach_doctor() -> str:
    """查看 agent-reach 安装与各渠道健康状态（不联网，秒回）。"""
    return json.dumps(run_cli(["doctor"], timeout=60), ensure_ascii=False)


@mcp.tool()
def agent_reach_check(channel: str = "", search_only: bool = False, timeout: float = 0) -> str:
    """对渠道做一次联网冒烟测试（会真实发请求，较慢）。channel 留空 = 全部默认渠道。"""
    argv = ["check"]
    if channel:
        argv.append(channel)
    if search_only:
        argv.append("--search")
    lim = timeout or 60
    argv += ["--timeout", str(lim)]
    out = run_cli(argv, timeout=lim + 30)
    _reset_cooldowns()
    return json.dumps(out, ensure_ascii=False)


# ---------------------------------------------------------------- REST routes
@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    try:
        ver = run_cli(["version"], timeout=20)
    except Exception as exc:  # pragma: no cover
        ver = {"ok": False, "error": str(exc)}
    return JSONResponse(
        {
            "ok": True,
            "service": "agent-reach-gateway",
            "mcp": "/mcp",
            "rest": ["/api/channels", "/api/call", "/api/read", "/api/doctor", "/api/check"],
            "uptime_s": int(time.time() - STARTED_AT),
            "version": ver.get("result", ver) if isinstance(ver, dict) else ver,
        }
    )


@mcp.custom_route("/api/channels", methods=["GET"])
async def api_channels(_: Request) -> JSONResponse:
    return JSONResponse(_channels(force=True))


@mcp.custom_route("/api/doctor", methods=["GET"])
async def api_doctor(_: Request) -> JSONResponse:
    return JSONResponse(run_cli(["doctor"], timeout=60))


async def _json_body(request: Request) -> Dict[str, Any]:
    try:
        body = await request.json()
        return body if isinstance(body, dict) else {}
    except Exception:
        return {}


@mcp.custom_route("/api/call", methods=["POST"])
async def api_call(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if body.get("argv"):
        argv = _norm_args(body["argv"])
    else:
        channel, action = body.get("channel"), body.get("action")
        if not channel or not action:
            return JSONResponse({"ok": False, "error": {"code": "BAD_INPUT", "message": "需要 channel+action 或 argv"}}, status_code=400)
        argv = [str(channel), str(action), *_norm_args(body.get("args"))]
        if body.get("backend"):
            argv += ["--backend", str(body["backend"])]
        if body.get("timeout"):
            argv += ["--timeout", str(body["timeout"])]
    return JSONResponse(run_cli(argv, timeout=float(body.get("timeout") or 0)))


@mcp.custom_route("/api/read", methods=["POST"])
async def api_read(request: Request) -> JSONResponse:
    body = await _json_body(request)
    url = body.get("url") or body.get("target")
    if not url:
        return JSONResponse({"ok": False, "error": {"code": "BAD_INPUT", "message": "需要 url"}}, status_code=400)
    argv = ["read", str(url)]
    if body.get("backend"):
        argv += ["--backend", str(body["backend"])]
    if body.get("timeout"):
        argv += ["--timeout", str(body["timeout"])]
    return JSONResponse(run_cli(argv, timeout=float(body.get("timeout") or 120)))


@mcp.custom_route("/api/check", methods=["POST"])
async def api_check(request: Request) -> JSONResponse:
    body = await _json_body(request)
    argv = ["check"]
    if body.get("channel"):
        argv.append(str(body["channel"]))
    if body.get("search_only"):
        argv.append("--search")
    lim = float(body.get("timeout") or 60)
    argv += ["--timeout", str(lim)]
    out = run_cli(argv, timeout=lim + 30)
    _reset_cooldowns()
    return JSONResponse(out)


app = mcp.streamable_http_app()

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")
