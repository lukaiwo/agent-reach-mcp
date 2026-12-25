# agent-reach-mcp

> 把 [Agent Reach](https://github.com/Panniantong/Agent-Reach) 变成**局域网可用的 MCP 服务和 REST API**：一个容器、一条命令，让任何支持 MCP 或 HTTP 的 Agent 都能读 GitHub / YouTube / B站 / V2EX / 网页。
>
> Unofficial MCP + REST gateway for [Agent Reach](https://github.com/Panniantong/Agent-Reach). One container, two interfaces: **MCP (streamable HTTP)** and **plain REST**. Read-only, no API fees.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](#license)
![Python](https://img.shields.io/badge/python-3.13-3776AB.svg)
![MCP](https://img.shields.io/badge/MCP-streamable--http-6E56CF.svg)

---

## 这个项目是干什么的

[Agent Reach](https://github.com/Panniantong/Agent-Reach) 是一个免费开源的多平台读取工具：一个 CLI，就能对 YouTube、B站、GitHub、V2EX、网页（以及需要登录的小红书 / Reddit / X / 雪球 等）做**只读搜索、读正文、读评论、取字幕**，统一输出 JSON。

它的原生形态是「本机 Agent 直接调 CLI」。但如果：

- 你的 Agent 跑在另一台机器 / 另一台电脑 / 手机上；
- 或者你用的客户端只支持 MCP 或只能发 HTTP 请求；
- 或者你不想在每台机器上重复安装依赖、维护登录态；

那就不方便了。**这个项目就是补上这一层**：把 Agent Reach 装进一个容器，用一小段 Python 同时暴露：

```
                     ┌──────────────────────────── 容器 agent-reach-mcp ────────────────────────────┐
  MCP 客户端 ────────▶  POST /mcp    (streamable HTTP, 无状态 JSON 响应)                            │
  (Claude / Cursor /   │        │                                                                 │
   WorkBuddy / …)      │        ▼                                                                 │
                     │   app.py  ── 并发/超时/冷却兜底 ──▶  subprocess: agent-reach <channel> <action>   │
  curl / 脚本 / 其他 ─▶  POST /api/call  POST /api/read  GET /api/channels  GET /health  …          │
  服务               │                                    │                                       │
                     │                                    ▼                                       │
                     │   /data/.agent-reach/  ← 数据卷：登录态、已装工具（bili-cli / ffmpeg）、状态   │
                     └─────────────────────────────────────────────────────────────────────────────┘
```

**能做什么：**

- ✅ 给 MCP 客户端提供 5 个工具：列渠道、通用调用、按链接读取、健康自检、联网冒烟
- ✅ 同时给普通 REST API，一条 `curl` 就能用
- ✅ 一个容器跑完，数据持久化在 `./d`，重启不丢登录态和工具
- ✅ 只读，不发帖不评论；所有返回都是 Agent Reach 原始 JSON，不删改字段
- ✅ 可选的网关层保护：超时上限、并发上限、自动清理上游的 1 小时渠道冷却

**不做什么：**

- ❌ 不替你登录任何平台（登录类渠道需要你自行扫码 / 放 cookie）
- ❌ 不修改上游代码，不重新分发上游源码
- ❌ 不带鉴权（按「内网可信环境」设计；要暴露公网请自行加反向代理和鉴权）

---

## 快速开始

### 方式 A：docker compose（推荐）

```bash
git clone https://github.com/lukaiwo/agent-reach-mcp.git
cd agent-reach-mcp
cp .env.example .env          # 可选：改端口等
docker compose up -d --build
docker compose logs -f        # 首次启动会自动跑 agent-reach setup（约 1 分钟，装默认渠道依赖）
```

### 方式 B：docker run

```bash
docker build -t agent-reach-mcp:latest .
docker run -d --name agent-reach-mcp --restart unless-stopped \
  -p 18390:18390 \
  -v "$PWD/d:/data" \
  agent-reach-mcp:latest
```

### 验证

```bash
curl http://127.0.0.1:18390/health
curl http://127.0.0.1:18390/api/channels | head -c 300
curl -X POST http://127.0.0.1:18390/api/call -H 'Content-Type: application/json' \
  -d '{"channel":"github","action":"search","args":["agent-reach","--limit","2"]}'
```

或者用仓库自带的脚本（`start / build / stop / restart / status / logs / health / setup / test / shell`）：

```bash
./start.sh start
./start.sh test
```

> 国内网络构建时若拉 GitHub Release 慢，在 `.env` 里设 `GH_MIRROR=https://ghfast.top/`（或任何可用前缀）再 `docker compose up -d --build`。

---

## 接入 MCP 客户端

服务器地址（streamable HTTP）：

```
http://<你的主机>:18390/mcp
```

常见客户端的 `mcpServers` 配置示例：

```json
{
  "mcpServers": {
    "agent-reach": {
      "type": "streamableHttp",
      "url": "http://192.0.2.10:18390/mcp",
      "timeout": 60000
    }
  }
}
```

> `192.0.2.10` 是文档示例地址，换成你自己的主机 / 局域网 IP 即可。

服务端是**无状态**的（不需要维护 `Mcp-Session-Id`，容器重启后客户端不用重连），返回 `application/json`（不是 SSE 流），兼容面更广。

### 提供的 MCP 工具

| 工具 | 说明 |
|---|---|
| `agent_reach_channels(channel="")` | 列出渠道、动作、参数（JSON，缓存 5 分钟）。动手前先调一次 |
| `agent_reach_call(channel, action, args=[], backend="", timeout=0)` | 核心：执行 `agent-reach <channel> <action> [args...]` |
| `agent_reach_read(url, backend="", timeout=0)` | 按域名自动选渠道读链接（正文 / 评论 / 字幕） |
| `agent_reach_doctor()` | 不联网的健康自检（哪些渠道装好了、工具有没有） |
| `agent_reach_check(channel="", search_only=False, timeout=0)` | 联网冒烟（慢；失败不会锁渠道） |

调用示例：

```python
agent_reach_call("github", "search", ["agent-reach", "--limit", "5"])
agent_reach_call("youtube", "search", ["python tutorial", "--limit", "3"])
agent_reach_call("bilibili", "search", ["大模型", "--limit", "3"])
agent_reach_call("v2ex", "hot", ["--limit", "5"])
agent_reach_read("https://github.com/Panniantong/Agent-Reach")
```

`args` 的规则：**必填参数按顺序放位置参数，可选参数用 `--name value` 平铺进列表**。不确定顺序时先调 `agent_reach_channels`。

---

## REST API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 存活检查 + 上游版本 |
| GET | `/api/channels` | 渠道 / 动作 / 参数清单（同 `channels`） |
| GET | `/api/doctor` | 健康自检（不联网） |
| POST | `/api/call` | 调用任意渠道动作：`{"channel","action","args","backend","timeout"}` 或 `{"argv":[...]}` |
| POST | `/api/read` | 读链接：`{"url","backend","timeout"}` |
| POST | `/api/check` | 联网冒烟：`{"channel","search_only","timeout"}` |

```bash
# 搜索 GitHub 仓库
curl -X POST http://127.0.0.1:18390/api/call -H 'Content-Type: application/json' \
  -d '{"channel":"github","action":"search","args":["agent-reach","--limit","3"]}'

# 等价写法：直接给 CLI 参数
curl -X POST http://127.0.0.1:18390/api/call -H 'Content-Type: application/json' \
  -d '{"argv":["v2ex","hot","--limit","3"]}'

# 读一条链接（自动按域名选渠道）
curl -X POST http://127.0.0.1:18390/api/read -H 'Content-Type: application/json' \
  -d '{"url":"https://github.com/Panniantong/Agent-Reach"}'

# 渠道冒烟
curl -X POST http://127.0.0.1:18390/api/check -H 'Content-Type: application/json' \
  -d '{"channel":"v2ex"}'
```

返回体就是 Agent Reach 的 JSON 信封（`ok` / `items` / `error` / `meta`），网关只额外加两个字段：`gateway_elapsed_ms`，以及失败时的 `stderr_tail`。

业务错误一律 **HTTP 200 + `"ok": false`**（只有参数缺失才 400），方便调用方统一按 `ok` 判断。

---

## 支持的渠道

由 Agent Reach 决定（`GET /api/channels` 看实时清单）。本镜像默认执行 `agent-reach setup`，装好 **default** 级别渠道：

| 渠道 | 能做什么 | 需要 |
|---|---|---|
| `github` | 搜仓库、读仓库 / README、读 issue 和 PR（含评论） | 无（未装 `gh` 时自动走 GitHub API 降级） |
| `youtube` | 搜视频、视频信息、字幕、语音转文字 | 无；转文字需 Groq / OpenAI Key |
| `bilibili` | 搜视频、视频信息、热门、字幕 | 无；**字幕需扫码登录** |
| `v2ex` | 热门、节点、帖子与回复、用户 | 无 |
| `web` | 网页搜索（Exa）、网页阅读（Jina Reader） | 无；见下方「已知限制」 |

**optional / experimental** 渠道（小红书、Reddit、X、雪球、Boss、LinkedIn、小宇宙、Facebook、Instagram）默认不装，需要时进容器手动加：

```bash
docker exec -it agent-reach-mcp agent-reach add xiaohongshu
docker exec -it agent-reach-mcp agent-reach login xiaohongshu   # 登录由你本人完成
docker exec -it agent-reach-mcp agent-reach doctor --text
```

> 登录态保存在 `./d/.agent-reach/`，只在本机，不会上传。

---

## 配置

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `HOST_PORT`（compose / start.sh） | `18390` | 宿主机监听端口；容器内固定 `18390` |
| `AR_PORT` | `18390` | 容器内监听端口 |
| `AR_MAX_CONCURRENCY` | `4` | 同时运行的 CLI 进程上限 |
| `AR_MAX_TIMEOUT` | `300` | 单次调用超时上限（秒） |
| `AR_DEFAULT_TIMEOUT` | `90` | 默认超时（秒） |
| `AR_AUTO_SETUP` | `1` | 首次启动是否自动跑 `agent-reach setup` |
| `AR_VERSION`（build arg） | `1.6.3` | 安装的 Agent Reach 版本（对应官方 release tag `v1.6.3`） |
| `GH_MIRROR`（build arg） | 空 | GitHub 下载加速前缀，留空直连 |

数据目录：`./d`（容器内 `/data`），包含 `.agent-reach/`（状态、登录会话、已装渠道工具）。删掉它就是全新安装。

---

## 工作方式 / 设计说明

- **薄壳**：`app.py`（不到 400 行）只做三件事：把请求翻译成 `agent-reach ...` 参数、并发/超时保护、原样返回 JSON。
- **MCP**：官方 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 的 `FastMCP`，`stateless_http=True` + `json_response=True`，路径 `/mcp`。
- **REST**：同一进程、同一端口，通过 `@mcp.custom_route` 挂载，不额外开端口。
- **安全**：`subprocess.Popen([...])` 列表参数直传，**不经过 shell**，没有命令注入面；超时用 `killpg` 清进程组。
- **上游冷却兜底**：Agent Reach 在收到 `RATE_LIMITED` 时会给整个渠道记 1 小时 `cooldowns`，之后连正常后端也会被挡。网关在返回 `RATE_LIMITED` 时清掉该渠道冷却（`web` 额外清 `backend_health.web` 的暂停标记）；`check` 类诊断结束后清空全部冷却——避免「冒烟测一次，渠道锁一小时」。
- **首次启动自举**：`entrypoint.sh` 检测到没有 `state.json` 时自动执行 `agent-reach setup`，装好 `bili-cli`、`ffmpeg` 等默认依赖。

---

## 已知限制

1. **`web` 渠道不稳定**：网页搜索走 Exa 公共 MCP、网页阅读走 Jina Reader 匿名接口，两条都受出口 IP 的免费额度 / 反爬影响，可能间歇 `HTTP 429` 或 SSL EOF；上游目前不支持配置 Jina Key。通用网页搜索建议直接用 Agent 客户端自带的搜索工具。
2. **`agent-reach check` 全量很慢**（>75s），容易被网关超时 → 建议按单渠道查：`{"channel":"v2ex"}`。另外容器里没装 `gh` CLI，`github` 冒烟会报 `RATE_LIMITED`，但真实搜索会自动走 `github-api` 正常返回。
3. **登录类渠道**（小红书 / X / Reddit 等）在无头容器里首次登录需要扫码或导入浏览器 cookie，需要手动操作。
4. **YouTube `transcribe`** 需要 Groq 或 OpenAI Key：`docker exec -it agent-reach-mcp agent-reach configure groq-key`（Key 别贴进聊天 / 别写进仓库）。
5. 无鉴权：默认局域网用；暴露公网请前置反代 + 鉴权 + HTTPS。
6. 上游项目平台接口随时可能变；本项目跟着 `AR_VERSION` 升级。

---

## 排障

```bash
./start.sh logs 100                       # 网关日志
./start.sh health                         # /health
docker exec agent-reach-mcp agent-reach doctor --text   # 渠道与工具状态
docker exec agent-reach-mcp agent-reach channels        # 渠道 / 动作 / 参数
docker exec agent-reach-mcp ls -la /data/.agent-reach   # 数据卷内容
```

| 症状 | 原因 / 处理 |
|---|---|
| 构建时 `pip install ... whl` 超时 | 设 `GH_MIRROR` 用 GitHub 加速前缀；或检查能否访问 `github.com` / `objects.githubusercontent.com` |
| 首次启动 `/api/channels` 超时 | `setup` 还在装依赖，等日志出现 setup 完成（或 `./start.sh logs` 看进度） |
| 某渠道 `NEED_LOGIN` | 该功能要登录：`docker exec -it agent-reach-mcp agent-reach login <渠道>` |
| `RATE_LIMITED` | 平台限流，稍后重试；网关已自动清冷却，不会锁死 |
| 容器重启后渠道丢了 | 检查是否挂载了 `./d:/data`（数据必须持久化） |

---

## 目录结构

```
agent-reach-mcp/
├── app.py                 # MCP + REST 网关（唯一的核心代码）
├── entrypoint.sh          # 首次启动自动 setup
├── Dockerfile             # python:3.13-slim + mcp + 官方 agent-reach wheel
├── docker-compose.yml     # 一条命令起服务
├── start.sh               # 无 compose 时的启停 / 自检脚本
├── .env.example           # 端口、版本、加速前缀
├── LICENSE                # 本项目 MIT
├── UPSTREAM_LICENSE.txt   # 上游 Agent Reach 的 MIT 许可原文
└── THIRD_PARTY_NOTICES.md # 第三方声明与合规说明
```

---

## Credits / 来源与许可

- **上游核心**：[**Panniantong/Agent-Reach**](https://github.com/Panniantong/Agent-Reach) — *Agent Reach: internet access for AI agents*，**MIT License，Copyright (c) 2025 Agent Eyes**。本项目构建镜像时通过其**官方 GitHub Release** 下载 wheel，不自带、不修改其源码；上游 MIT 许可原文见 [`UPSTREAM_LICENSE.txt`](./UPSTREAM_LICENSE.txt)。
- **关系声明**：本项目是**非官方**封装（unofficial），与上游作者无隶属或背书关系。上游唯一官网 / 云服务为 `https://agent-reach.ai`；PyPI 上的同名 `agent-reach` 包不是上游项目，请勿混装。
- **运行时**：[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)（MIT）。
- 更多第三方依赖许可见 [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md)。

## License

本项目（`app.py`、`entrypoint.sh`、`Dockerfile`、`docker-compose.yml`、`start.sh` 等）采用 **MIT License**，Copyright (c) 2026 lukaiwo，见 [`LICENSE`](./LICENSE)。上游 Agent Reach 仍归其作者所有，按其 MIT 许可分发。

**免责声明**：本工具仅做公开信息的只读读取，请遵守目标平台的服务条款与当地法律法规；因使用本工具产生的任何后果由使用者自行承担。
