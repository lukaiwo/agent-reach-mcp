FROM python:3.13-slim

ARG AR_VERSION=1.6.3
# 国内网络构建时可传镜像前缀，例如：--build-arg GH_MIRROR=https://ghfast.top/
ARG GH_MIRROR=""

ENV PYTHONUNBUFFERED=1 \
    PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/ \
    PIP_TRUSTED_HOST=mirrors.aliyun.com \
    HOME=/data \
    XDG_CACHE_HOME=/data/.cache \
    AR_PORT=18390

WORKDIR /app

# 依赖分两层：MCP SDK 先装（缓存友好），再装 Agent Reach 官方 release wheel
RUN pip install --no-cache-dir "mcp==1.30.0"
RUN pip install --no-cache-dir \
      "${GH_MIRROR}https://github.com/Panniantong/Agent-Reach/releases/download/v${AR_VERSION}/agent_reach-${AR_VERSION}-py3-none-any.whl" \
 && agent-reach version

COPY entrypoint.sh /app/entrypoint.sh
COPY app.py /app/app.py
RUN chmod +x /app/entrypoint.sh

EXPOSE 18390
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["python", "-u", "/app/app.py"]
