"""评价情感分类结构化输出：JSON Schema 唯一来源（提示词与校验共用同一处定义）。

``SentimentOutput`` 同时驱动：
1) 运行时提示词里的输出 JSON Schema（``output_json_schema()``）；
2) LLM 输出的 Pydantic 字段校验（类型 / 枚举 / 必填 / 范围）。
"""
from __future__ import annotations

from enum import Enum
from typing import List

from pydantic import BaseModel, ConfigDict, Field


class SentimentLabel(str, Enum):
    """情感标签（枚举写全，禁止 LLM 自由发挥）。"""
    positive = "positive"
    negative = "negative"
    neutral = "neutral"


SENTIMENT_LABELS: List[str] = [e.value for e in SentimentLabel]


class ReviewEntity(BaseModel):
    """评价中抽取到的实体/维度及其情感。"""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="实体/维度名，如 物流、质量、价格、服务、包装")
    sentiment: SentimentLabel = Field(description="该实体的情感极性")
    confidence: float = Field(ge=0, le=1, description="该实体情感的置信度 0~1")


class SentimentOutput(BaseModel):
    """情感分类结构化输出（顶层）。"""
    model_config = ConfigDict(extra="forbid")

    sentiment: SentimentLabel = Field(description="整体情感极性")
    confidence: float = Field(ge=0, le=1, description="整体置信度 0~1")
    entities: List[ReviewEntity] = Field(description="抽取到的实体/维度及其情感；无则空数组")


def output_json_schema() -> dict:
    """提示词与校验共用的 JSON Schema（单一来源）。"""
    return SentimentOutput.model_json_schema()
