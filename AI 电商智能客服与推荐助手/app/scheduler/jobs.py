"""定时任务注册表 + 内置任务（每日报表 / 预警扫描）。

``alert_scan`` 复用 ``app.warning.WarningEngine``（规则 + 幂等 + 通知），
把数据库商品聚合成每商品的指标快照后交给引擎扫描落库。
"""
from __future__ import annotations

from sqlalchemy import select

from ..models import Order, OrderItem, Product, Review, Ticket, User
from ..enums import TicketType


class Job:
    def __init__(self, name, run, key):
        self.name = name
        self.run = run          # (session, now) -> dict
        self.key = key          # (now) -> 幂等键


JOBS: dict = {}


def register(name, run, key) -> None:
    JOBS[name] = Job(name, run, key)


def get(name):
    return JOBS.get(name)


def _day_key(now) -> str:
    return f"daily_report:{now.strftime('%Y-%m-%d')}"


def _hour_key(now) -> str:
    return f"alert_scan:{now.strftime('%Y-%m-%dT%H')}"


def daily_report(session, now) -> dict:
    """每日报表：当日订单数 + 金额汇总。"""
    orders = session.execute(select(Order)).scalars().all()
    total_amount = round(sum(float(o.pay_amount) for o in orders), 2)
    return {"date": now.strftime("%Y-%m-%d"), "order_count": len(orders), "total_amount": total_amount}


# ---------- 预警扫描 ----------

def _product_snapshots(session) -> list:
    """把 DB 聚合为每商品指标快照（stock / negative_rate / refund_rate）。"""
    products = session.execute(select(Product)).scalars().all()
    reviews = session.execute(select(Review)).scalars().all()
    tickets = session.execute(select(Ticket)).scalars().all()
    order_items = session.execute(select(OrderItem)).scalars().all()

    neg: dict = {}
    tot: dict = {}
    for r in reviews:
        tot[r.product_id] = tot.get(r.product_id, 0) + 1
        if r.rating <= 2:
            neg[r.product_id] = neg.get(r.product_id, 0) + 1

    refund: dict = {}
    for t in tickets:
        if t.type == TicketType.refund and t.product_id is not None:
            refund[t.product_id] = refund.get(t.product_id, 0) + 1

    sold: dict = {}
    for oi in order_items:
        sold[oi.product_id] = sold.get(oi.product_id, 0) + oi.quantity

    snapshots = []
    for p in products:
        n = tot.get(p.id, 0)
        snapshots.append({
            "product_id": str(p.id),
            "stock_quantity": p.stock_quantity,
            "negative_rate": (neg.get(p.id, 0) / n) if n else 0.0,
            "refund_rate": (refund.get(p.id, 0) / sold[p.id]) if sold.get(p.id) else 0.0,
        })
    return snapshots


def _build_notifier():
    """预警通知：写站内收件箱给管理员（店长）。失败不影响预警落库。"""
    from ..db import SessionLocal
    from ..notify import NotificationDispatcher

    dispatcher = NotificationDispatcher()

    def notifier(w) -> bool:
        session = SessionLocal()
        try:
            admin = session.execute(select(User).where(User.username == "admin")).scalars().first()
            if admin is None:
                return False
            dispatcher.dispatch(session, {
                "event_id": f"warn_{w.warning_id}",
                "title": f"运营预警：{w.rule_key}",
                "content": f"商品 {w.product_id}：{w.basis}",
            }, [admin.id])
            return True
        except Exception:  # noqa: BLE001
            return False
        finally:
            session.close()
    return notifier


def alert_scan(session, now) -> dict:
    """预警扫描：库存<5 / 差评率>10% / 退款率>5%，走 WarningEngine（幂等落库 + 通知）。"""
    from ..warning import WarningEngine

    snapshots = _product_snapshots(session)
    result = WarningEngine(notifier=_build_notifier()).scan(
        session, snapshots, today=now.strftime("%Y-%m-%d")
    )
    return {"scanned_at": now.isoformat(), "warning_count": result["count"], "warnings": result["warnings"]}


register("daily_report", daily_report, _day_key)
register("alert_scan", alert_scan, _hour_key)
