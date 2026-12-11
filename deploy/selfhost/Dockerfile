# 简报运行环境。代码不打进镜像：每次运行前从 GitHub 拉最新 main 到 /data/repo，
# 所以改了 feeds.yaml / Python 代码只要 push，下次运行自动生效，不用重建镜像。
FROM python:3.12-slim
RUN apt-get update -qq \
    && apt-get install -y -qq --no-install-recommends git curl ca-certificates tzdata epubcheck \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 \
    UV_CACHE_DIR=/data/uv-cache \
    UV_PROJECT_ENVIRONMENT=/data/venv \
    UV_LINK_MODE=copy
WORKDIR /app
COPY run.sh scheduler.py ./
RUN sed -i 's/\r$//' run.sh && chmod +x run.sh
VOLUME ["/data", "/out"]
ENTRYPOINT ["python", "/app/scheduler.py"]
