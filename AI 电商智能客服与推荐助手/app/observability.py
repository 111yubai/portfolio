"""日志/监控/可观测性：structlog 结构化日志 + LLM 指标 + 敏感脱敏 + 成本告警。

- 结构化日志，每条带 request_id 可追踪；
- 每次 LLM 调用记录 provider/tokens/耗时/成本；
- 错误日志含完整堆栈；敏感信息（key/token 原文）脱敏；
- 关键指标可查询（MetricsCollector.snapshot）；成本/错误率超阈值告警。
"""
from __future__ import annotations

import logging
import sys
import threading
from contextlib import contextmanager
from typing import Optional

import structlog

# ---------- 敏感字段脱敏 ----------
SENSITIVE_KEYS = ("api_key", "api-key", "apikey", "secret", "token", "password", "authorization", "access_token")


def _is_sensitive(key) -> bool:
    return any(s in str(key).lower() for s in SENSITIVE_KEYS)


def redact(obj):
    """递归脱敏：敏感 key 的值替换为 ``***``。"""
    if isinstance(obj, dict):
        return {k: ("***" if _is_sensitive(k) else redact(v)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact(v) for v in obj]
    return obj


# ---------- 日志 ----------
def setup_logging(level: int = logging.INFO, renderer=None) -> None:
    """配置 structlog（结构化 JSON，含时间戳 + 完整堆栈）。renderer 可注入供测试。"""
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer or structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=True,
    )


def get_logger():
    return structlog.get_logger()


@contextmanager
def request_context(request_id: str):
    """绑定 request_id 到当前请求上下文（可追踪）。"""
    token = structlog.contextvars.bind_contextvars(request_id=request_id)
    try:
        yield
    finally:
        structlog.contextvars.unbind_contextvars(token)


def log_error(logger, event: str, error: BaseException, **kw) -> None:
    """错误日志：含完整堆栈（exc_info），且脱敏。"""
    logger.error(event, error=str(error), exc_info=error, **redact(kw))


# ---------- 指标 ----------
class MetricsCollector:
    """LLM 指标收集器：调用次数 / token / 成本 / 延迟 / 错误率。"""

    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.llm_calls = 0
            self.total_tokens = 0
            self.total_cost = 0.0
            self.total_latency_ms = 0.0
            self.errors = 0

    def record_llm_call(self, provider: str, tokens: int = 0, cost: float = 0.0,
                        latency_ms: float = 0.0, error: Optional[str] = None) -> None:
        with self._lock:
            self.llm_calls += 1
            self.total_tokens += int(tokens or 0)
            self.total_cost += float(cost or 0.0)
            self.total_latency_ms += float(latency_ms or 0.0)
            if error:
                self.errors += 1

    def snapshot(self) -> dict:
        with self._lock:
            n = self.llm_calls
            return {
                "llm_calls": n,
                "total_tokens": self.total_tokens,
                "total_cost": round(self.total_cost, 6),
                "avg_latency_ms": round(self.total_latency_ms / n, 2) if n else 0.0,
                "errors": self.errors,
                "error_rate": round(self.errors / n, 4) if n else 0.0,
            }


# 全局单例（可查询指标）
metrics = MetricsCollector()


def record_llm_call(provider: str, tokens: int = 0, cost: float = 0.0,
                    latency_ms: float = 0.0, error: Optional[str] = None) -> None:
    """记录一次 LLM 调用：写指标 + 结构化日志（脱敏）。"""
    metrics.record_llm_call(provider, tokens, cost, latency_ms, error)
    log = get_logger()
    if error:
        log.error("llm_call_failed", provider=provider, tokens=tokens, cost=cost,
                  latency_ms=latency_ms, error=str(error))
    else:
        log.info("llm_call", provider=provider, tokens=tokens, cost=cost, latency_ms=latency_ms)


# ---------- 告警 ----------
ERROR_RATE_THRESHOLD = 0.05
COST_THRESHOLD = 50.0  # ¥50/天


class CostAlerter:
    """成本/错误率告警。"""

    def __init__(self, cost_threshold: float = COST_THRESHOLD,
                 error_rate_threshold: float = ERROR_RATE_THRESHOLD):
        self.cost_threshold = cost_threshold
        self.error_rate_threshold = error_rate_threshold
        self.alerts: list = []

    def check(self, snapshot: dict) -> list:
        """检查指标快照，返回告警列表。"""
        alerts = []
        if snapshot["total_cost"] > self.cost_threshold:
            alerts.append({"type": "cost", "severity": "warning",
                           "message": f"成本 {snapshot['total_cost']} > ¥{self.cost_threshold}/天"})
        if snapshot["error_rate"] > self.error_rate_threshold:
            alerts.append({"type": "error_rate", "severity": "warning",
                           "message": f"错误率 {snapshot['error_rate']:.2%} > {self.error_rate_threshold:.0%}"})
        self.alerts.extend(alerts)
        return alerts
