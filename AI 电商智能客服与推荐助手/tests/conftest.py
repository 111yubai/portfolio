"""pytest 公共 fixture。

- ``session``：每个测试一个全新 SQLite 文件库（create_all + 外键 pragma），完全隔离。
- 迁移正确性由 ``test_migration.py`` 单独用 alembic 验证。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

# 测试环境禁用真实外部 API（确定性 + 不耗真实额度）。
# 必须在 app.config 的 _load_dotenv 之前设置（其用 setdefault，已存在的空值不会被覆盖）。
for _k in ("DEEPSEEK_API_KEY", "QWEN_API_KEY", "TEXT_EMBEDDING_API_KEY",
           "MIMO_VLM_API_KEY", "GLM4V_API_KEY", "BAIDU_OCR_API_KEY", "BAIDU_OCR_SECRET_KEY",
           "CHROMA_PERSIST_DIR", "SCHEDULER_ENABLED"):
    os.environ[_k] = ""

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.models import Base  # noqa: E402


@pytest.fixture
def session(tmp_path):
    """每个测试一个独立的 SQLite 数据库 + Session，测试结束即销毁。"""
    db_path = tmp_path / "test.db"
    eng = create_engine(f"sqlite:///{db_path}", future=True)

    @event.listens_for(eng, "connect")
    def _fk(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(eng)
    s = sessionmaker(bind=eng, expire_on_commit=False)()
    yield s
    s.close()
    eng.dispose()
