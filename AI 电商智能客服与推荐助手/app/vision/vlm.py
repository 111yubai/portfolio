"""VLM 视觉引擎：走视觉链（mimo-v2.5 → glm-4v）。"""
from __future__ import annotations

import base64
import json


class VLMEngine:
    """VLM 引擎接口：``recognize(data) -> {'text','confidence','fields'}``，失败抛异常。"""
    name = "vlm"

    def recognize(self, data: bytes) -> dict:
        raise NotImplementedError


class LLMVLMEngine(VLMEngine):
    """基于 LLMClient 视觉链的 VLM 识别。"""
    name = "llm_vlm"

    def __init__(self, client, default_confidence: float = 0.9):
        self.client = client
        self.default_confidence = default_confidence

    def recognize(self, data: bytes) -> dict:
        b64 = base64.b64encode(data).decode()
        prompt = (
            "请识别图片中的文字，并抽取结构化字段（规格标签/条形码/瑕疵描述等）。"
            '只输出 JSON：{"text": "识别出的全部文字", "confidence": 0.0~1.0, "fields": {...}}'
        )
        result = self.client.generate_vision(
            prompt, b64,
            temperature=0.3, response_format={"type": "json_object"}, max_tokens=500,
        )
        try:
            parsed = json.loads(result.text)
            if not isinstance(parsed, dict):
                raise ValueError("非对象")
        except Exception:
            parsed = {"text": result.text, "fields": {}}
        text = parsed.get("text", result.text or "")
        fields = parsed.get("fields", {})
        confidence = float(parsed.get("confidence", self.default_confidence))
        return {"text": text, "confidence": confidence, "fields": fields if isinstance(fields, dict) else {}}
