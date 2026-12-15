"""Prompt / 配置版本管理：语义化版本 + 快照 + 热更新 + 一键回滚 + 审计。

- 每个配置项带 version + 变更记录（谁/何时/改了什么）；
- prompt 存 prompts/ 目录 + 版本号，代码引用版本不硬编码正文；
- 热更新：改配置即时生效（缓存失效），不用重启；
- 回滚：保留历史，一键回滚到上一版本，回滚写审计；
- 非法配置（缺字段/枚举错）→ 拒绝加载 + 告警，不静默用坏配置。
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from sqlalchemy import select

from .models import ConfigVersion

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"

START_VERSION = "1.0.0"


def _next_version(current: str) -> str:
    parts = current.split(".")
    major = int(parts[0]) if parts[0].isdigit() else 0
    minor = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    patch = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
    return f"{major}.{minor}.{patch + 1}"


def default_validator(key: str, value) -> Optional[str]:
    """默认校验：返回 None 表示合法，否则返回错误信息。"""
    if key.startswith("prompt_"):
        if not isinstance(value, str) or not value.strip():
            return "prompt 配置必须是非空字符串"
    elif key.startswith("persona_"):
        required = {"name", "system_prompt", "tools"}
        if not isinstance(value, dict) or not required.issubset(value):
            missing = required - (set(value) if isinstance(value, dict) else set())
            return f"persona 配置缺字段：{missing or required}"
    elif key.startswith("threshold_"):
        if not isinstance(value, dict) or "value" not in value:
            return "threshold 配置缺字段 value"
    elif key.startswith("skill_"):
        required = {"name", "tools"}
        if not isinstance(value, dict) or not required.issubset(value):
            return "skill 配置缺字段：name/tools"
    return None


class ConfigManager:
    """版本化配置管理器（无内存持久态，热更新靠缓存失效）。"""

    def __init__(self, validate_fn: Optional[Callable[[str, object], Optional[str]]] = None):
        self.validate_fn = validate_fn or default_validator
        self._cache: dict = {}   # key -> (version, value)
        self.alerts: list = []   # 告警：被拒绝的非法配置

    # ---------- 读（热更新：缓存命中/失效后读最新） ----------
    def get(self, session, key: str, default=None):
        if key in self._cache:
            return self._cache[key][1]
        latest = self._latest(session, key)
        if latest is None:
            return default
        self._cache[key] = (latest.version, latest.value)
        return latest.value

    def get_version(self, session, key: str, version: str):
        rec = session.execute(
            select(ConfigVersion).where(ConfigVersion.config_key == key, ConfigVersion.version == version)
        ).scalar_one_or_none()
        return rec.value if rec is not None else None

    # ---------- 写（校验 → 新版本 → 快照 → 热更新失效） ----------
    def set(self, session, key: str, value, changed_by: str = "", note: str = "") -> dict:
        err = self.validate_fn(key, value)
        if err:
            self.alerts.append({"key": key, "error": err, "changed_by": changed_by})  # 告警
            return {"status": "rejected", "error": err}

        latest = self._latest(session, key)
        version = _next_version(latest.version) if latest else START_VERSION
        rec = ConfigVersion(config_key=key, version=version, value=value,
                            changed_by=changed_by, change_note=note)
        session.add(rec)
        session.commit()

        # 热更新：缓存失效，下次读最新
        self._cache.pop(key, None)
        # prompt 存 prompts/ 目录 + 版本号
        if key.startswith("prompt_") and isinstance(value, str):
            self._write_prompt_file(key, version, value)
        return {"status": "ok", "key": key, "version": version}

    # ---------- 回滚（写审计） ----------
    def history(self, session, key: str) -> list:
        recs = session.execute(
            select(ConfigVersion).where(ConfigVersion.config_key == key).order_by(ConfigVersion.id.desc())
        ).scalars().all()
        return [
            {"version": r.version, "value": r.value, "changed_by": r.changed_by,
             "change_note": r.change_note, "created_at": r.created_at.isoformat()}
            for r in recs
        ]

    def rollback(self, session, key: str, changed_by: str = "") -> dict:
        """一键回滚到上一版本（回滚本身记为一次新版本 + 审计）。"""
        hist = self.history(session, key)
        if len(hist) < 2:
            return {"error": f"{key} 没有可回滚的历史版本"}
        current, previous = hist[0], hist[1]
        return self._apply(session, key, previous["value"], changed_by,
                           note=f"回滚到 {previous['version']}")

    def rollback_to(self, session, key: str, version: str, changed_by: str = "") -> dict:
        """回滚到指定版本。"""
        rec = session.execute(
            select(ConfigVersion).where(ConfigVersion.config_key == key, ConfigVersion.version == version)
        ).scalar_one_or_none()
        if rec is None:
            return {"error": f"版本 {version} 不存在"}
        return self._apply(session, key, rec.value, changed_by, note=f"回滚到 {version}")

    # ---------- 内部 ----------
    def _latest(self, session, key: str):
        return session.execute(
            select(ConfigVersion).where(ConfigVersion.config_key == key).order_by(ConfigVersion.id.desc())
        ).scalars().first()

    def _has_version(self, session, key: str, version: str) -> bool:
        return session.execute(
            select(ConfigVersion.id).where(ConfigVersion.config_key == key, ConfigVersion.version == version)
        ).scalar_one_or_none() is not None

    def _apply(self, session, key: str, value, changed_by: str, note: str) -> dict:
        latest = self._latest(session, key)
        version = _next_version(latest.version) if latest else START_VERSION
        rec = ConfigVersion(config_key=key, version=version, value=value,
                            changed_by=changed_by, change_note=note)
        session.add(rec)
        session.commit()
        self._cache.pop(key, None)
        return {"status": "ok", "key": key, "version": version, "note": note}

    @staticmethod
    def _write_prompt_file(key: str, version: str, text: str) -> str:
        PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
        path = PROMPTS_DIR / f"{key}@{version}.txt"
        path.write_text(text, encoding="utf-8")
        return str(path)

    @staticmethod
    def load_prompt_file(key: str, version: str) -> str:
        """按版本从 prompts/ 目录加载 prompt（代码引用版本，不硬编码正文）。"""
        return (PROMPTS_DIR / f"{key}@{version}.txt").read_text(encoding="utf-8")
