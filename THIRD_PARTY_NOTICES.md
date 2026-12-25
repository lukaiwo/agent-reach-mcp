# Third-party notices / 第三方声明

## Agent Reach（上游核心）

- **项目**：Agent Reach — *Internet access for AI agents: one CLI with JSON output to search and read the web, YouTube, GitHub, V2EX and more.*
- **仓库**：https://github.com/Panniantong/Agent-Reach
- **官方发布通道**：https://github.com/Panniantong/Agent-Reach/releases （本项目构建镜像时从此处下载官方 wheel，不在本仓库内分发其源码或二进制）
- **许可证**：MIT License，**Copyright (c) 2025 Agent Eyes**（原文见 [`UPSTREAM_LICENSE.txt`](./UPSTREAM_LICENSE.txt)）
- **关系说明**：本项目是**非官方**封装（unofficial gateway）。本项目不修改、不重打包上游代码，只是把官方 CLI 装进容器，再用 MCP / REST 把它暴露出来。上游作者与本项目无隶属或背书关系。
- **上游安全提示（原文要点）**：
  - Agent Reach 唯一官方网站 / 云服务域名为 `https://agent-reach.ai`；
  - **PyPI 上同名的 `agent-reach` 包与本项目无关**，请勿 `pip install agent-reach`；
  - 开源版只读、不发帖，登录态仅保存在本机 `~/.agent-reach/`。

## Agent Reach 的默认渠道依赖（由上游在首次 `agent-reach setup` 时按需安装）

这些依赖在容器首次启动时由上游 CLI 自行安装到 `$HOME/.agent-reach/tools/`，本仓库不包含它们，其许可证以各自项目为准：

| 依赖 | 用途 | 许可（以项目为准） |
|---|---|---|
| [bilibili-cli](https://pypi.org/project/bilibili-cli/) | B站 搜索/视频信息 | 见 PyPI 项目页 |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | YouTube 搜索/字幕 | Unlicense |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | 自带 ffmpeg 供音视频处理 | BSD-2-Clause |
| [requests](https://requests.readthedocs.io/) / [loguru](https://github.com/Delgan/loguru) / [PyYAML](https://pyyaml.org/) | 上游运行时依赖 | Apache-2.0 / MIT / MIT |

## 本项目使用的运行时

- [Model Context Protocol Python SDK](https://github.com/modelcontextprotocol/python-sdk)（`mcp==1.30.0`）— MIT
- Docker 基础镜像 `python:3.13-slim` — PSF / Debian 各自许可

## MIT 许可证合规说明

上游 MIT 许可要求：**在软件的所有副本或重要部分中保留版权声明与许可声明**。
本项目因此：
1. 在 `README.md` 的 Credits / License 段落署名上游项目与版权方；
2. 在 [`UPSTREAM_LICENSE.txt`](./UPSTREAM_LICENSE.txt) 中保留上游 MIT 许可全文与 `Copyright (c) 2025 Agent Eyes`；
3. 不在本仓库重新分发上游源码；运行时仍可通过上游 release 获得其完整代码。

## 本仓库 LICENSE 范围说明
- 根目录 `LICENSE` 仅覆盖本项目自有代码（MIT，Copyright (c) 2026 lukaiwo）；
- 本仓库不包含上游 Agent Reach 源码副本，上游代码/二进制按其自身 MIT 许可（Copyright (c) 2025 Agent Eyes，见 `UPSTREAM_LICENSE.txt`）分发。
