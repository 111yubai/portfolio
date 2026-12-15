"""上下文管理测试：组装优先级 / 超预算丢最旧 / 文档截断 / 摘要阈值 / token 估算。"""
from __future__ import annotations

from app.llm.context import ContextManager


# ---------- token 估算 ----------

def test_estimate_tokens():
    cm = ContextManager()
    assert cm.estimate_tokens("") == 0
    assert cm.estimate_tokens("你好") == 1        # 2 中文 ≈ 1 token
    assert cm.estimate_tokens("你好世界") == 2     # 4 中文 ≈ 2 token
    assert cm.estimate_tokens("hello") == 2       # 5 英文 ≈ 2 token


# ---------- 摘要阈值（恰好 = 阈值） ----------

def test_should_summarize_threshold():
    cm = ContextManager(summary_threshold=20)
    assert cm.should_summarize(list(range(20)), 20) is True   # 恰好 = 阈值 → 触发
    assert cm.should_summarize(list(range(19)), 20) is False
    assert cm.should_summarize(list(range(21)), 20) is True


# ---------- 组装优先级 ----------

def test_assemble_priority():
    cm = ContextManager(max_tokens=1000)
    result = cm.assemble_context("SYS", "PERSONA", ["m1", "m2", "m3"], relevant_docs=["doc1"])
    assert result.startswith("SYS\n\nPERSONA")
    idx = {k: result.index(k) for k in ("SYS", "PERSONA", "doc1", "m1", "m2", "m3")}
    assert idx["SYS"] < idx["PERSONA"] < idx["doc1"] < idx["m1"] < idx["m2"] < idx["m3"]


# ---------- 超预算：丢最旧 + 插提示 ----------

def test_assemble_over_budget():
    cm = ContextManager(max_tokens=8)  # 极小预算
    messages = [f"msg{i}" for i in range(10)]  # 每条 ~1 token
    result = cm.assemble_context("SYS", "P", messages)
    assert "[早期" in result and "条消息已省略]" in result
    assert "msg0" not in result  # 最旧被丢弃
    assert "msg9" in result      # 最新保留


def test_assemble_exact_budget_no_omit():
    # 预算足够 → 不丢消息、不插提示
    cm = ContextManager(max_tokens=100)
    result = cm.assemble_context("S", "P", ["a", "b", "c"])
    assert "条消息已省略" not in result
    assert "a" in result and "c" in result


# ---------- 文档截断（超长截断，不丢整篇） ----------

def test_doc_truncation():
    cm = ContextManager(doc_chunk_chars=10)
    long_doc = "A" * 100
    result = cm.assemble_context("SYS", "P", ["m1"], relevant_docs=[long_doc])
    assert "A" * 10 in result      # 截断到 10 字符
    assert "A" * 11 not in result  # 超出部分被截掉


def test_doc_truncation_multiple_docs():
    cm = ContextManager(doc_chunk_chars=5)
    result = cm.assemble_context("SYS", "P", ["m"], relevant_docs=["1234567890", "abcdef"])
    assert "12345" in result and "67890" not in result
    assert "abcde" in result and "f" not in result
