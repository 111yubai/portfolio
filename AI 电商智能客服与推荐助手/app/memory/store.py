"""短期记忆：SQLite 键值存储（复用模板 4 的 AgentMemory）。

命名空间 = ("user", 对象ID, 记忆类型)；对象ID 为用户主键，记忆类型为
preference/fact/event/constraint。``get_store()`` 返回单例。
"""
from __future__ import annotations

from sqlalchemy import select

from ..enums import MemoryType
from ..models import AgentMemory


class MemoryStore:
    """短期记忆键值存储（无状态，session 由调用方传入）。"""

    def put(self, session, namespace, key, value) -> None:
        """写入（upsert）一条短期记忆。"""
        _, object_id, memory_type = self._parse(namespace)
        rec = session.execute(
            select(AgentMemory).where(AgentMemory.user_id == object_id, AgentMemory.mem_key == key)
        ).scalar_one_or_none()
        if rec is None:
            rec = AgentMemory(user_id=object_id, memory_type=memory_type, mem_key=key, mem_value=value)
            session.add(rec)
        else:
            rec.memory_type = memory_type
            rec.mem_value = value
        session.commit()

    def get(self, session, namespace, key, default=None):
        """读取一条记忆；无记录返回 default，不报错。"""
        _, object_id, _ = self._parse(namespace)
        rec = session.execute(
            select(AgentMemory).where(AgentMemory.user_id == object_id, AgentMemory.mem_key == key)
        ).scalar_one_or_none()
        return rec.mem_value if rec is not None else default

    def recent(self, session, namespace, n: int = 10):
        """取最近 n 条记忆（按写入顺序倒序）。"""
        _, object_id, memory_type = self._parse(namespace)
        recs = session.execute(
            select(AgentMemory)
            .where(AgentMemory.user_id == object_id, AgentMemory.memory_type == memory_type)
            .order_by(AgentMemory.id.desc())
            .limit(n)
        ).scalars().all()
        return [r.mem_value for r in recs]

    def get_preference(self, session, user_id, key, default=None):
        """读配置偏好：等价 get(("user", user_id, "preference"), key, default)。"""
        return self.get(session, ("user", user_id, "preference"), key, default)

    @staticmethod
    def _parse(namespace):
        object_type, object_id, memory_type = namespace
        if object_type != "user":
            raise ValueError(f"短期记忆目前仅支持对象类型 'user'，收到 {object_type!r}")
        try:
            mt = MemoryType(memory_type)
        except ValueError:
            raise ValueError(f"非法记忆类型：{memory_type!r}（允许 {[m.value for m in MemoryType]}）") from None
        return object_type, object_id, mt


_store: MemoryStore | None = None


def get_store() -> MemoryStore:
    """返回短期记忆存储单例。"""
    global _store
    if _store is None:
        _store = MemoryStore()
    return _store
