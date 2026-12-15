"""数据库引擎与会话管理。

- 开发：SQLite（默认），自动开启 ``PRAGMA foreign_keys=ON`` 以强制外键约束。
- 生产：MySQL（通过 ``DATABASE_URL=mysql+pymysql://...`` 注入）。
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import DATABASE_URL
from .models import Base  # noqa: F401  —— 导入以注册全部模型到 Base.metadata

_IS_SQLITE = DATABASE_URL.startswith("sqlite")

engine: Engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if _IS_SQLITE else {},
    future=True,
)


if _IS_SQLITE:
    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


@contextmanager
def session_scope() -> Iterator[Session]:
    """事务上下文：成功提交，异常回滚（不留半条数据）。"""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI 依赖注入用。"""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def init_db() -> None:
    """非迁移环境下的建表入口（生产必须用 Alembic 迁移，禁止手动建表）。"""
    Base.metadata.create_all(engine)
