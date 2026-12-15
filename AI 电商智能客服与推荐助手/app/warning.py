"""规则预警引擎：库存<5 / 差评率>10%/周 / 退款率>5%/周，阈值可配置。

- 满足条件 → 生成预警记录（warning_logs）+ 触发通知店长；
- 幂等：同一商品同一规则同日不重复预警；
- 预警可处理/关闭，处理记录可查；命中附依据（哪个指标超阈值）；
- 定时扫描（scan）+ 事件驱动（scan 单商品）。
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional
from uuid import uuid4

from sqlalchemy import select

from .models import WarningLog


# ---------- 规则（条件可配置，阈值从配置表注入） ----------

def rule_stock(product: dict, threshold: float) -> dict:
    """库存预警：stock_quantity < threshold。"""
    stock = product.get("stock_quantity", 0)
    if stock < threshold:
        return {"hit": True, "value": float(stock), "threshold": float(threshold),
                "basis": f"库存 {stock} < 阈值 {threshold}"}
    return {"hit": False}


def rule_negative_rate(product: dict, threshold: float) -> dict:
    """差评率预警：negative_rate > threshold。"""
    rate = product.get("negative_rate", 0.0)
    if rate > threshold:
        return {"hit": True, "value": float(rate), "threshold": float(threshold),
                "basis": f"差评率 {rate:.1%} > 阈值 {threshold:.1%}"}
    return {"hit": False}


def rule_refund_rate(product: dict, threshold: float) -> dict:
    """退款率预警：refund_rate > threshold。"""
    rate = product.get("refund_rate", 0.0)
    if rate > threshold:
        return {"hit": True, "value": float(rate), "threshold": float(threshold),
                "basis": f"退款率 {rate:.1%} > 阈值 {threshold:.1%}"}
    return {"hit": False}


RULES = {
    "stock": rule_stock,
    "negative_rate": rule_negative_rate,
    "refund_rate": rule_refund_rate,
}


class WarningEngine:
    """规则预警引擎。"""

    DEFAULT_THRESHOLDS = {"stock": 5.0, "negative_rate": 0.10, "refund_rate": 0.05}

    def __init__(self, thresholds: Optional[dict] = None,
                 notifier: Optional[Callable[[WarningLog], bool]] = None):
        self.thresholds = self._normalize(thresholds)
        self.notifier = notifier

    @staticmethod
    def _normalize(thresholds: Optional[dict]) -> dict:
        """阈值非法（非数值/负数）→ 回退默认。"""
        out = dict(WarningEngine.DEFAULT_THRESHOLDS)
        for k, v in (thresholds or {}).items():
            if k in out and isinstance(v, (int, float)) and v >= 0:
                out[k] = float(v)
        return out

    # ---------- 扫描 ----------
    def scan(self, session, products: list, today: Optional[str] = None) -> dict:
        """扫描商品快照，命中规则生成预警（幂等）。返回生成的预警 ID 列表。"""
        today = today or datetime.now().strftime("%Y-%m-%d")
        created = []
        for p in products:
            pid = p.get("product_id", "")
            for rule_key, rule_fn in RULES.items():
                result = rule_fn(p, self.thresholds[rule_key])
                if not result["hit"]:
                    continue
                # 幂等：同商品同规则同日已预警 → 跳过
                if self._already_warned(session, pid, rule_key, today):
                    continue
                w = WarningLog(
                    warning_id=f"warn_{uuid4().hex[:12]}", product_id=pid, rule_key=rule_key,
                    metric_value=result["value"], threshold=result["threshold"],
                    basis=result["basis"], status="open", notify_status="pending", warn_date=today,
                )
                session.add(w)
                session.commit()
                self._notify(session, w)
                created.append(w.warning_id)
        return {"warnings": created, "count": len(created)}

    def _already_warned(self, session, product_id: str, rule_key: str, warn_date: str) -> bool:
        return session.execute(
            select(WarningLog).where(
                WarningLog.product_id == product_id,
                WarningLog.rule_key == rule_key,
                WarningLog.warn_date == warn_date,
            )
        ).scalar_one_or_none() is not None

    def _notify(self, session, warning: WarningLog) -> None:
        """通知店长；失败不丢预警记录（已落库），只标记 notify_status。"""
        if self.notifier is None:
            return
        try:
            warning.notify_status = "sent" if self.notifier(warning) else "failed"
        except Exception:
            warning.notify_status = "failed"
        session.commit()

    # ---------- 处理 / 查询 ----------
    def close(self, session, warning_id: str) -> dict:
        """关闭预警（处理）。"""
        w = session.execute(select(WarningLog).where(WarningLog.warning_id == warning_id)).scalar_one_or_none()
        if w is None:
            return {"error": f"预警 {warning_id} 不存在"}
        w.status = "closed"
        session.commit()
        return {"warning_id": warning_id, "status": "closed"}

    def get_warning(self, session, warning_id: str) -> Optional[dict]:
        w = session.execute(select(WarningLog).where(WarningLog.warning_id == warning_id)).scalar_one_or_none()
        return self._to_dict(w) if w else None

    def list_warnings(self, session, status: Optional[str] = None) -> list:
        stmt = select(WarningLog).order_by(WarningLog.id.desc())
        if status:
            stmt = stmt.where(WarningLog.status == status)
        return [self._to_dict(w) for w in session.execute(stmt).scalars().all()]

    @staticmethod
    def _to_dict(w: WarningLog) -> dict:
        return {"warning_id": w.warning_id, "product_id": w.product_id, "rule_key": w.rule_key,
                "metric_value": w.metric_value, "threshold": w.threshold, "basis": w.basis,
                "status": w.status, "notify_status": w.notify_status, "warn_date": w.warn_date}
