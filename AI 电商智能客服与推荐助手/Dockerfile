# 后端：FastAPI + uvicorn（生产镜像，MySQL/Redis 由 docker-compose 提供）
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 先装依赖（利用层缓存；requirements 变更才重建）
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用源码与配置（.env 不入镜像，由运行时环境变量注入）
COPY app ./app
COPY configs ./configs
COPY prompts ./prompts
COPY alembic ./alembic
COPY alembic.ini .
COPY schema.sql .

EXPOSE 8000

# 健康检查（liveness）
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
