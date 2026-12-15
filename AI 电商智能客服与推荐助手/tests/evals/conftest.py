"""Evals pytest fixtures：确保根目录在 sys.path，提供 target + golden。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.evals.golden import GOLDEN  # noqa: E402
from tests.evals.mock_target import mock_target  # noqa: E402


@pytest.fixture
def target():
    return mock_target


@pytest.fixture
def golden():
    return GOLDEN
