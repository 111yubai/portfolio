"""项目根 conftest：把带连字符的技能目录加入 sys.path，使 pytest 能按顶层模块名导入。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# kebab-case 技能目录 → sys.path（测试以顶层名 handler / schemas 导入）
for _d in ("ticket-handling",):
    _p = str(ROOT / _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)
