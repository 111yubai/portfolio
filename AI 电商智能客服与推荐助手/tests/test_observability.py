"""日志/监控/可观测性测试：request_id / LLM 指标 / 敏感脱敏 / 告警。"""
from __future__ import annotations

import pytest
import structlog

from app.observability import (
    CostAlerter,
    get_logger,
    metrics,
    record_llm_call,
    redact,
    request_context,
    setup_logging,
)


# ---------- 敏感脱敏 ----------

def test_redact_sensitive_keys():
    assert redact({"api_key": "sk-123", "name": "alice"}) == {"api_key": "***", "name": "alice"}
    assert redact({"Authorization": "Bearer xyz"}) == {"Authorization": "***"}
    assert redact({"nested": {"secret": "s"}}) == {"nested": {"secret": "***"}}
    assert redact([{"token": "t"}]) == [{"token": "***"}]


def test_redact_keeps_non_sensitive():
    assert redact({"name": "alice", "age": 3}) == {"name": "alice", "age": 3}


# ---------- 请求日志（request_id 可追踪） ----------

def test_request_context_binds_request_id():
    with request_context("req-123"):
        assert structlog.contextvars.get_contextvars()["request_id"] == "req-123"


def test_log_with_request_id():
    captured = []

    def renderer(logger, method_name, event_dict):
        captured.append(event_dict.copy())
        return ""

    setup_logging(renderer=renderer)
    with request_context("req-1"):
        get_logger().info("hello", name="world")
    assert captured[0]["request_id"] == "req-1"
    assert captured[0]["name"] == "world"


# ---------- LLM 指标 ----------

def test_record_llm_call_metrics():
    metrics.reset()
    record_llm_call("deepseek", tokens=100, cost=0.5, latency_ms=50.0)
    s = metrics.snapshot()
    assert s["llm_calls"] == 1
    assert s["total_tokens"] == 100
    assert s["total_cost"] == 0.5
    assert s["avg_latency_ms"] == 50.0
    assert s["errors"] == 0
    assert s["error_rate"] == 0.0


def test_record_llm_failure_metrics():
    metrics.reset()
    record_llm_call("deepseek", error="timeout")
    s = metrics.snapshot()
    assert s["errors"] == 1
    assert s["error_rate"] == 1.0


# ---------- 告警 ----------

def test_cost_alert():
    a = CostAlerter(cost_threshold=50.0)
    alerts = a.check({"total_cost": 60.0, "error_rate": 0.01})
    assert any(x["type"] == "cost" for x in alerts)


def test_error_rate_alert():
    a = CostAlerter(error_rate_threshold=0.05)
    alerts = a.check({"total_cost": 10.0, "error_rate": 0.1})
    assert any(x["type"] == "error_rate" for x in alerts)


def test_no_alert_under_threshold():
    a = CostAlerter(cost_threshold=50.0, error_rate_threshold=0.05)
    alerts = a.check({"total_cost": 10.0, "error_rate": 0.01})
    assert alerts == []


# ---------- LLM 客户端集成 ----------

def test_llm_client_records_metrics():
    from app.llm import LLMClient, MockProvider
    from app.observability import MetricsCollector

    m = MetricsCollector()

    def ok(i, payload):
        return {"text": "hi", "tokens": 10, "cost": 0.001}

    client = LLMClient({"text": [MockProvider("deepseek", "text", ok)], "embedding": []}, metrics=m)
    client.generate_text("hi")
    s = m.snapshot()
    assert s["llm_calls"] == 1
    assert s["total_tokens"] == 10
    assert s["total_cost"] == 0.001
    assert s["errors"] == 0


def test_llm_client_cost_circuit_breaker():
    """累计成本超上限 → 熔断，不再调用 LLM。"""
    from app.llm import LLMClient, LLMError, MockProvider
    from app.observability import MetricsCollector

    m = MetricsCollector()
    m.record_llm_call("deepseek", tokens=1000, cost=100.0)  # 已超 50 上限
    client = LLMClient({"text": [MockProvider("deepseek")]}, metrics=m, cost_limit=50.0)
    with pytest.raises(LLMError, match="成本熔断"):
        client.generate_text("hi")
