"""通用 LLM 结构化输出引擎：解析 → 字段校验 → 重试喂错 → 兜底。

与具体业务无关；业务侧只需提供：
- 已渲染的 system / user 提示词；
- 一个 Pydantic 模型（Schema 单一来源，负责类型 / 枚举 / 必填 / 范围校验）；
- 可选的领域交叉校验（需要输入上下文才能判断的规则，如价格/库存一致性）。

失败语义：
- ``ok``          通过；
- ``needs_human`` 重试耗尽仍未通过，需人工（绝不向下游传脏数据）；
- ``failed``      LLM 调用本身失败（全 provider 失败等）。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Callable, Optional

from pydantic import BaseModel, ValidationError


@dataclass
class StructuredResult:
    status: str  # ok / needs_human / failed
    data: Optional[dict] = None
    error: Optional[str] = None
    attempts: int = 0

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def extract_json(text: str) -> Any:
    """从 LLM 原始输出中提取 JSON 对象。

    - 剥离 Markdown 代码围栏；
    - 直接 ``json.loads``；
    - 兜底：扫描第一个平衡花括号块。
    失败抛 ``ValueError``。
    """
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    if start != -1:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start:i + 1])
                    except json.JSONDecodeError:
                        break
    raise ValueError("无法从 LLM 输出中提取合法 JSON")


def _validation_errors(e: ValidationError) -> list:
    out = []
    for err in e.errors():
        loc = ".".join(str(x) for x in err.get("loc", []))
        out.append(f"{loc}: {err.get('msg', '')}" if loc else err.get("msg", ""))
    return out


def run_structured(
    *,
    system_prompt: str,
    user_prompt: str,
    model: type[BaseModel],
    llm_call: Callable[..., str],
    llm_config: dict,
    max_retries: int = 2,
    extra_validate: Optional[Callable[[BaseModel], list]] = None,
) -> StructuredResult:
    """结构化输出编排（含重试 + 兜底）。

    流程：调 LLM（response_format=json_object 强制 JSON）→ 解析
         → Pydantic 校验 → 领域交叉校验 → 通过即返回；
         失败把错误喂回 LLM 重试，最多 ``max_retries`` 次，仍失败返回 needs_human。
    """
    last_errors: list = []
    attempts = 0
    for _ in range(max_retries + 1):
        attempts += 1
        prompt = system_prompt + "\n\n" + user_prompt
        if last_errors:
            prompt += ("\n\n【你上一次的输出未通过校验，错误如下，请修正后仅重新输出合法 JSON】\n"
                       + "\n".join(f"- {e}" for e in last_errors))

        try:
            text = llm_call(prompt, **llm_config)
        except Exception as e:  # 全 provider 失败 / 网络异常等硬失败
            return StructuredResult(status="failed", error=f"LLM 调用失败：{e}", attempts=attempts)

        try:
            data = extract_json(text)
        except ValueError as e:
            last_errors = [f"JSON 解析失败：{e}"]
            continue

        try:
            obj = model.model_validate(data)
        except ValidationError as e:
            last_errors = _validation_errors(e)
            continue

        if extra_validate is not None:
            errs = extra_validate(obj)
            if errs:
                last_errors = list(errs)
                continue

        return StructuredResult(status="ok", data=obj.model_dump(mode="json"), attempts=attempts)

    return StructuredResult(
        status="needs_human",
        error="；".join(last_errors or ["未知错误"]),
        attempts=attempts,
    )
