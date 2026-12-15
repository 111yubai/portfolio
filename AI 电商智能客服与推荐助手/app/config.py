"""应用配置：从环境变量 / .env 读取。

- DATABASE_URL：开发 SQLite，生产 mysql+pymysql://...
- JWT_SECRET：生产必须改成强随机值
"""
from __future__ import annotations

import os
from pathlib import Path


def _load_dotenv() -> None:
    """极简 .env 加载（不覆盖已存在的环境变量）。"""
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()

DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./app.db")

# 认证（生产必须通过 .env 覆盖 JWT_SECRET）
JWT_SECRET: str = os.getenv("JWT_SECRET", "dev-secret-change-me")
ACCESS_TOKEN_TTL: int = int(os.getenv("ACCESS_TOKEN_TTL", "3600"))      # 1 小时
REFRESH_TOKEN_TTL: int = int(os.getenv("REFRESH_TOKEN_TTL", "604800"))  # 7 天

# 白名单端点（无需认证）
AUTH_WHITELIST = ("/health", "/auth/login", "/auth/register", "/auth/refresh")

# 后台任务执行器：false=进程内线程（开发/测试），true=Celery（生产，需 redis + worker）
CELERY_ENABLED: bool = os.getenv("CELERY_ENABLED", "false").lower() == "true"
CELERY_BROKER_URL: str = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")

# 定时调度器（APScheduler，预警扫描/日报）：true=随应用启动，测试环境置 false
SCHEDULER_ENABLED: bool = os.getenv("SCHEDULER_ENABLED", "true").lower() == "true"

# 临时提权（break-glass）有效时长（秒）
BREAKGLASS_TTL: int = int(os.getenv("BREAKGLASS_TTL", "300"))

# 多模态识别（OCR / VLM）
BAIDU_OCR_API_KEY: str = os.getenv("BAIDU_OCR_API_KEY", "")
BAIDU_OCR_SECRET_KEY: str = os.getenv("BAIDU_OCR_SECRET_KEY", "")
OCR_CONFIDENCE_THRESHOLD: float = float(os.getenv("OCR_CONFIDENCE_THRESHOLD", "0.85"))
UPLOAD_DIR: str = os.getenv("UPLOAD_DIR", "./uploads")
MAX_UPLOAD_SIZE: int = int(os.getenv("MAX_UPLOAD_SIZE", str(5 * 1024 * 1024)))

# 向量库持久化目录（空 = 进程内内存 ChromaDB，仅测试/演示；生产设 ./chroma_data 重启不丢）
CHROMA_PERSIST_DIR: str = os.getenv("CHROMA_PERSIST_DIR", "")
