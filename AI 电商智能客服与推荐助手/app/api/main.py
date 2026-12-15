"""FastAPI 应用：模板 11 全量端点，接模板 10 鉴权 + 模板 8 信封 + 模板 4 CRUD/service + 模板 13 异步。

管线：参数校验(422) → 鉴权(require_permission) → service/CRUD → 统一信封(ok) → 返回。
"""
from __future__ import annotations

import hashlib
import json
import os
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, File, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, Response, StreamingResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

from .. import tasks as async_tasks
from ..approval import ApprovalManager
from ..config import BREAKGLASS_TTL, CELERY_ENABLED, MAX_UPLOAD_SIZE, SCHEDULER_ENABLED
from ..config_version import ConfigManager
from ..db import get_db
from ..enums import KnowledgeStatus, KnowledgeType, MessageRole, ProductStatus, ReviewStatus, SecurityAction, SessionStatus, TicketStatus, TicketType, UserRole
from ..models import AgentMessage, AgentSession, CartItem, Category, ConfigVersion, KnowledgeSource, LLMInteraction, Order, Product, Review, SchedulerRun, Ticket, User
from ..observability import metrics as app_metrics
from ..rbac import owner_column, row_scope
from ..result import Result
from ..services import abandon_refund, chat_answer, create_refund_ticket, decide_refund, recommend_products, recommend_with_llm
from ..services.knowledge import rebuild_knowledge, reindex_products
from ..services.checkout import checkout_cart
from ..etl import export_orders_csv, export_orders_excel, export_products_csv, import_products_csv
from ..scheduler import run_job
from ..scheduler.lifecycle import start_scheduler, stop_scheduler
from ..warning import WarningEngine
from ..services.breakglass import get_active_breakglass, open_breakglass
from ..vision import OversizeError, UnsupportedFormatError, review_recognition, save_upload, validate_and_route
from ..sse import SSE_HEADERS
from ..stream_agent import build_streaming_agent
from .audit import audit_security
from .errors import ApiError, ErrorCode, register_exception_handlers
from .schemas import (
    ApprovalDecisionRequest,
    BreakGlassRequest,
    CartItemCreate,
    CartItemUpdate,
    ChatRequest,
    ChatResumeRequest,
    ConfigSetRequest,
    KnowledgeCreate,
    LoginRequest,
    OrderOut,
    ProductCreate,
    ProductOut,
    ProductUpdate,
    RecommendRequest,
    RefreshRequest,
    RefundRequest,
    RegisterRequest,
    ReviewAnalyzeRequest,
    ReviewCreate,
    TicketCreate,
    TicketDecision,
    TicketReply,
    UserOut,
    VisionReviewRequest,
    ok,
)
from .security import (
    RateLimiter,
    create_access_token,
    create_refresh_token,
    decode_token,
    enforce_row_scope,
    get_current_user,
    hash_password,
    rate_limited,
    require_permission,
    verify_password,
)


def get_pagination(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)) -> dict:
    return {"page": page, "page_size": page_size}


def _factory(db: Session):
    """从当前请求 session 派生同库的 session_factory（供后台线程使用，测试可随 get_db 覆盖）。"""
    return sessionmaker(bind=db.get_bind(), expire_on_commit=False)


def _scope_filter(user: dict, model, resource: str):
    scope = row_scope(user["role"], resource)
    if scope == "all":
        return None
    if scope == "own":
        col = owner_column(resource)
        return getattr(model, col) == user["sub"]
    if scope == "assigned":
        return model.assigned_agent_id == user["sub"]
    return None


def _unwrap(result: Result):
    """Result → 数据；失败映射为 ApiError。"""
    if not result.ok:
        status = {"NOT_FOUND": 404, "FORBIDDEN": 403, "VALIDATION_ERROR": 422}.get(result.error_code, 400)
        raise ApiError(status, result.error_code, result.message)
    return result.data


def _require_admin(user: dict) -> None:
    """仅管理员可访问（deny by default）。"""
    if user["role"] != UserRole.admin.value:
        raise ApiError(403, ErrorCode.FORBIDDEN.value, "仅管理员可访问")


def _safe_reindex_products(db: Session) -> None:
    """商品变更后尽力重建商品知识向量索引；失败不影响商品 CRUD 结果。"""
    try:
        reindex_products(db)
    except Exception:  # noqa: BLE001 —— 索引失败（如 embedding 服务不可用）不阻断商品操作
        pass


_config_manager = ConfigManager()  # 版本化配置管理器（无内存持久态，热更新靠缓存失效）


@asynccontextmanager
async def _lifespan(app: FastAPI):
    if SCHEDULER_ENABLED:
        start_scheduler()
    yield
    if SCHEDULER_ENABLED:
        stop_scheduler()


def create_app() -> FastAPI:
    app = FastAPI(title="AI 电商智能客服与推荐助手 API", version="1.0.0", lifespan=_lifespan)
    register_exception_handlers(app)
    # 跨域：允许前端开发服务器（Vite 5173）访问；可用 CORS_ORIGINS 覆盖
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    limiter = RateLimiter(limit=2, window=60)

    public = APIRouter()
    protected = APIRouter(dependencies=[Depends(get_current_user)])

    # ================= 白名单 =================
    @public.get("/health")
    def health():
        return ok({"status": "ok"})

    @public.get("/health/ready")
    def health_ready(db: Session = Depends(get_db)):
        """就绪探针：依赖（数据库）可用才返回 ready。"""
        try:
            db.execute(text("SELECT 1"))
            return ok({"status": "ready"})
        except Exception as e:  # noqa: BLE001 —— 依赖不可用 → 503
            raise ApiError(503, ErrorCode.INTERNAL_ERROR.value, f"依赖不可用：{e}")

    @public.get("/metrics")
    def metrics():
        """Prometheus 文本格式：LLM 调用次数/token/成本/延迟/错误率（可被 Prometheus 抓取）。"""
        snap = app_metrics.snapshot()
        body = (
            "# HELP llm_calls_total 总 LLM 调用次数\n"
            "# TYPE llm_calls_total counter\n"
            f"llm_calls_total {snap['llm_calls']}\n"
            "# TYPE llm_total_tokens counter\n"
            f"llm_total_tokens {snap['total_tokens']}\n"
            "# TYPE llm_total_cost gauge\n"
            f"llm_total_cost {snap['total_cost']}\n"
            "# TYPE llm_errors_total counter\n"
            f"llm_errors_total {snap['errors']}\n"
            "# TYPE llm_avg_latency_ms gauge\n"
            f"llm_avg_latency_ms {snap['avg_latency_ms']}\n"
        )
        return PlainTextResponse(body)

    @public.post("/auth/register")
    def register(body: RegisterRequest, db: Session = Depends(get_db)):
        if db.execute(select(User).where(User.username == body.username)).scalar_one_or_none() is not None:
            raise ApiError(422, ErrorCode.VALIDATION_ERROR.value, "用户名已存在")
        user = User(username=body.username, password_hash=hash_password(body.password),
                    role=UserRole.customer, email=body.email)
        db.add(user)
        db.commit()
        db.refresh(user)
        audit_security(db, SecurityAction.register, "auth", operator={"sub": user.id, "role": user.role.value},
                       resource_id=user.username)
        db.commit()
        return ok(UserOut.model_validate(user).model_dump(mode="json"), message="registered")

    @public.post("/auth/login")
    def login(body: LoginRequest, db: Session = Depends(get_db)):
        user = db.execute(select(User).where(User.username == body.username)).scalar_one_or_none()
        if user is None or not verify_password(body.password, user.password_hash):
            raise ApiError(401, ErrorCode.UNAUTHORIZED.value, "用户名或密码错误")
        audit_security(db, SecurityAction.login, "auth", operator={"sub": user.id, "role": user.role.value},
                       resource_id=user.username)
        db.commit()
        return ok({
            "access_token": create_access_token(user.id, user.role.value),
            "refresh_token": create_refresh_token(user.id, user.role.value),
            "token_type": "Bearer",
            "user": UserOut.model_validate(user).model_dump(mode="json"),
        })

    @public.post("/auth/refresh")
    def refresh(body: RefreshRequest):
        payload = decode_token(body.refresh_token, expected_type="refresh")
        if payload is None:
            raise ApiError(401, ErrorCode.UNAUTHORIZED.value, "refresh token 无效或已过期")
        return ok({"access_token": create_access_token(payload["sub"], payload["role"]), "token_type": "Bearer"})

    @public.get("/_boom")
    def boom():
        raise RuntimeError("boom")

    @public.get("/limited")
    def limited(_: None = Depends(rate_limited(limiter))):
        return ok({"status": "ok"})

    # ================= 商品 =================
    @protected.get("/categories")
    def list_categories(db: Session = Depends(get_db), _: dict = Depends(get_current_user)):
        rows = db.execute(select(Category).order_by(Category.id)).scalars().all()
        return ok({"items": [{"id": c.id, "name": c.name, "slug": c.slug} for c in rows]})

    @protected.get("/products")
    def list_products(pag: dict = Depends(get_pagination), db: Session = Depends(get_db),
                      keyword: str | None = None, category_id: int | None = None,
                      _: dict = Depends(require_permission("product", "read"))):
        stmt = select(Product)
        if keyword:
            stmt = stmt.where(Product.name.contains(keyword))
        if category_id is not None:
            stmt = stmt.where(Product.category_id == category_id)
        total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
        items = db.execute(stmt.order_by(Product.id)
                           .offset((pag["page"] - 1) * pag["page_size"]).limit(pag["page_size"])).scalars().all()
        return ok({"items": [ProductOut.model_validate(p).model_dump(mode="json") for p in items],
                   "total": total, "page": pag["page"], "page_size": pag["page_size"]})

    @protected.get("/products/{product_id}")
    def get_product(product_id: int, db: Session = Depends(get_db),
                    _: dict = Depends(require_permission("product", "read"))):
        p = db.get(Product, product_id)
        if p is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"商品 {product_id} 不存在")
        return ok(ProductOut.model_validate(p).model_dump(mode="json"))

    @protected.post("/products")
    def create_product(body: ProductCreate, db: Session = Depends(get_db),
                       user: dict = Depends(require_permission("product", "write"))):
        p = Product(sku=body.sku, name=body.name, price=body.price, category_id=body.category_id,
                    stock_quantity=body.stock_quantity, status=ProductStatus.on_sale)
        db.add(p)
        db.commit()
        db.refresh(p)
        audit_security(db, SecurityAction.product_update, "product", operator=user, resource_id=str(p.id))
        db.commit()
        _safe_reindex_products(db)
        return ok(ProductOut.model_validate(p).model_dump(mode="json"), message="created")

    @protected.put("/products/{product_id}")
    def update_product(product_id: int, body: ProductUpdate, db: Session = Depends(get_db),
                       user: dict = Depends(require_permission("product", "write"))):
        p = db.get(Product, product_id)
        if p is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"商品 {product_id} 不存在")
        if body.name is not None:
            p.name = body.name
        if body.price is not None:
            p.price = body.price
        if body.stock_quantity is not None:
            p.stock_quantity = body.stock_quantity
        db.commit()
        db.refresh(p)
        audit_security(db, SecurityAction.product_update, "product", operator=user, resource_id=str(product_id))
        db.commit()
        _safe_reindex_products(db)
        return ok(ProductOut.model_validate(p).model_dump(mode="json"))

    @protected.delete("/products/{product_id}")
    def delete_product(product_id: int, db: Session = Depends(get_db),
                       user: dict = Depends(require_permission("product", "delete"))):
        p = db.get(Product, product_id)
        if p is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"商品 {product_id} 不存在")
        db.delete(p)
        audit_security(db, SecurityAction.product_delete, "product", operator=user, resource_id=str(product_id))
        db.commit()
        _safe_reindex_products(db)
        return ok({"deleted_id": product_id})

    @protected.post("/recommend")
    def recommend(body: RecommendRequest, db: Session = Depends(get_db),
                  _: dict = Depends(require_permission("product", "recommend"))):
        result = recommend_with_llm(db, body.query, body.top_k)

        def gen():
            yield "event: recommend\n"
            yield f"data: {json.dumps(result, ensure_ascii=False)}\n\n"
            yield "event: done\n"
            yield f"data: {json.dumps({'message': '完成'}, ensure_ascii=False)}\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    # ================= 购物车 =================
    @protected.get("/cart")
    def get_cart(db: Session = Depends(get_db), user: dict = Depends(require_permission("cart", "read"))):
        rows = db.execute(
            select(CartItem, Product)
            .join(Product, CartItem.product_id == Product.id)
            .where(CartItem.user_id == user["sub"])
        ).all()
        return ok([{
            "id": i.id, "product_id": i.product_id, "quantity": i.quantity, "selected": i.selected,
            "name": p.name, "sku": p.sku, "price": float(p.price),
            "subtotal": round(float(p.price) * i.quantity, 2),
        } for i, p in rows])

    @protected.post("/cart/items")
    def add_cart_item(body: CartItemCreate, db: Session = Depends(get_db),
                      user: dict = Depends(require_permission("cart", "write"))):
        if db.get(Product, body.product_id) is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"商品 {body.product_id} 不存在")
        item = db.execute(select(CartItem).where(CartItem.user_id == user["sub"],
                                                 CartItem.product_id == body.product_id)).scalar_one_or_none()
        if item is None:
            item = CartItem(user_id=user["sub"], product_id=body.product_id, quantity=body.quantity)
            db.add(item)
        else:
            item.quantity += body.quantity
        db.commit()
        return ok({"product_id": body.product_id, "quantity": body.quantity}, message="added")

    @protected.put("/cart/items/{item_id}")
    def update_cart_item(item_id: int, body: CartItemUpdate, db: Session = Depends(get_db),
                         user: dict = Depends(require_permission("cart", "write"))):
        item = db.get(CartItem, item_id)
        if item is None or item.user_id != user["sub"]:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"购物车条目 {item_id} 不存在")
        if body.quantity is not None:
            item.quantity = body.quantity
        if body.selected is not None:
            item.selected = body.selected
        db.commit()
        return ok({"id": item.id, "quantity": item.quantity, "selected": item.selected})

    @protected.delete("/cart/items/{item_id}")
    def delete_cart_item(item_id: int, db: Session = Depends(get_db),
                         user: dict = Depends(require_permission("cart", "delete"))):
        item = db.get(CartItem, item_id)
        if item is None or item.user_id != user["sub"]:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"购物车条目 {item_id} 不存在")
        db.delete(item)
        db.commit()
        return ok({"deleted_id": item_id})

    @protected.post("/cart/checkout")
    def checkout(db: Session = Depends(get_db),
                 user: dict = Depends(require_permission("cart", "write"))):
        """结算购物车：生成待支付订单并清空购物车。"""
        result = checkout_cart(db, user["sub"])
        return ok(_unwrap(result), message="created")

    # ================= 订单 =================
    @protected.get("/orders")
    def list_orders(pag: dict = Depends(get_pagination), db: Session = Depends(get_db),
                    user: dict = Depends(require_permission("order", "read"))):
        cond = _scope_filter(user, Order, "order")
        base = select(Order).where(cond) if cond is not None else select(Order)
        total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
        items = db.execute(base.order_by(Order.id.desc())
                           .offset((pag["page"] - 1) * pag["page_size"]).limit(pag["page_size"])).scalars().all()
        return ok({"items": [
            {**OrderOut.model_validate(o).model_dump(mode="json"),
             "product_names": [it.product_name for it in o.items]}
            for o in items
        ], "total": total, "page": pag["page"], "page_size": pag["page_size"]})

    @protected.get("/orders/{order_id}")
    def get_order(order_id: int, db: Session = Depends(get_db),
                  user: dict = Depends(require_permission("order", "read"))):
        o = db.get(Order, order_id)
        if o is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"订单 {order_id} 不存在")
        enforce_row_scope(user, "order", owner_id=o.user_id)
        logistics = {"company": o.logistics_company, "tracking_no": o.tracking_no, "status": o.logistics_status.value}
        return ok({"order": OrderOut.model_validate(o).model_dump(mode="json"), "logistics": logistics})

    # ================= 评价 =================
    @protected.post("/reviews")
    def create_review(body: ReviewCreate, db: Session = Depends(get_db),
                      user: dict = Depends(require_permission("review", "write"))):
        if db.get(Product, body.product_id) is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"商品 {body.product_id} 不存在")
        r = Review(product_id=body.product_id, user_id=user["sub"], rating=body.rating,
                   content=body.content, status=ReviewStatus.published)
        db.add(r)
        db.commit()
        db.refresh(r)
        return ok({"id": r.id, "rating": r.rating, "status": r.status.value})

    @protected.get("/products/{product_id}/reviews")
    def list_reviews(product_id: int, pag: dict = Depends(get_pagination), db: Session = Depends(get_db),
                     _: dict = Depends(require_permission("review", "read"))):
        base = select(Review).where(Review.product_id == product_id)
        total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
        items = db.execute(base.order_by(Review.id)
                           .offset((pag["page"] - 1) * pag["page_size"]).limit(pag["page_size"])).scalars().all()
        return ok({"items": [{"id": r.id, "rating": r.rating, "content": r.content, "sentiment": r.sentiment.value if r.sentiment else None} for r in items],
                   "total": total, "page": pag["page"], "page_size": pag["page_size"]})

    @protected.post("/reviews/analyze")
    def review_analyze(body: ReviewAnalyzeRequest, db: Session = Depends(get_db),
                       _: dict = Depends(require_permission("review", "read"))):
        if db.get(Product, body.product_id) is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"商品 {body.product_id} 不存在")
        factory = _factory(db)
        executor = async_tasks.CeleryExecutor() if CELERY_ENABLED else async_tasks.InProcessExecutor(factory)
        result = async_tasks.submit(factory, executor, "batch_process", {"product_id": body.product_id})
        return ok(_unwrap(result))

    # ================= 工单 / 审批门 =================
    @protected.get("/tickets")
    def list_tickets(pag: dict = Depends(get_pagination), db: Session = Depends(get_db),
                     user: dict = Depends(require_permission("ticket", "read"))):
        cond = _scope_filter(user, Ticket, "ticket")
        base = select(Ticket).where(cond) if cond is not None else select(Ticket)
        total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
        items = db.execute(base.order_by(Ticket.id)
                           .offset((pag["page"] - 1) * pag["page_size"]).limit(pag["page_size"])).scalars().all()
        return ok({"items": [{"ticket_id": t.ticket_id, "status": t.status.value, "type": t.type.value} for t in items],
                   "total": total, "page": pag["page"], "page_size": pag["page_size"]})

    @protected.get("/tickets/{ticket_id}")
    def get_ticket(ticket_id: str, db: Session = Depends(get_db),
                   user: dict = Depends(require_permission("ticket", "read"))):
        t = db.execute(select(Ticket).where(Ticket.ticket_id == ticket_id)).scalar_one_or_none()
        if t is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"工单 {ticket_id} 不存在")
        enforce_row_scope(user, "ticket", owner_id=t.user_id, assigned_agent_id=t.assigned_agent_id)
        return ok({"ticket_id": t.ticket_id, "type": t.type.value, "status": t.status.value,
                   "reason": t.reason, "resolution": t.resolution,
                   "refund_amount": float(t.refund_amount) if t.refund_amount is not None else None})

    @protected.post("/tickets")
    def create_ticket(body: TicketCreate, db: Session = Depends(get_db),
                      user: dict = Depends(require_permission("ticket", "write"))):
        if body.type not in {e.value for e in TicketType}:
            raise ApiError(422, ErrorCode.VALIDATION_ERROR.value, f"非法工单类型：{body.type}")
        t = Ticket(ticket_id=f"ticket_{uuid4().hex[:12]}", user_id=user["sub"], order_id=body.order_id,
                   type=TicketType(body.type), reason=body.reason, description=body.description, status=TicketStatus.open)
        db.add(t)
        db.commit()
        db.refresh(t)
        return ok({"ticket_id": t.ticket_id, "status": t.status.value}, message="created")

    @protected.post("/tickets/refund")
    def refund_ticket(body: RefundRequest, db: Session = Depends(get_db),
                      user: dict = Depends(require_permission("ticket", "refund"))):
        result = create_refund_ticket(db, user["sub"], body.order_id, body.reason, body.refund_amount)
        data = _unwrap(result)
        db.commit()
        if data.get("created"):
            audit_security(db, SecurityAction.refund_initiate, "ticket", operator=user,
                           resource_id=data["ticket_id"])
            db.commit()
        return ok(data)

    @protected.post("/tickets/{ticket_id}/approve")
    def approve_ticket(ticket_id: str, body: TicketDecision, db: Session = Depends(get_db),
                       user: dict = Depends(require_permission("ticket", "refund"))):
        result = decide_refund(db, ticket_id, "approve", user)
        data = _unwrap(result)
        audit_security(db, SecurityAction.refund_approve, "ticket", operator=user, resource_id=ticket_id)
        db.commit()
        return ok(data)

    @protected.post("/tickets/{ticket_id}/reject")
    def reject_ticket(ticket_id: str, body: TicketDecision, db: Session = Depends(get_db),
                      user: dict = Depends(require_permission("ticket", "refund"))):
        result = decide_refund(db, ticket_id, "reject", user)
        data = _unwrap(result)
        db.commit()
        return ok(data)

    @protected.post("/tickets/{ticket_id}/reply")
    def reply_ticket(ticket_id: str, body: TicketReply, db: Session = Depends(get_db),
                     user: dict = Depends(require_permission("ticket", "reply"))):
        t = db.execute(select(Ticket).where(Ticket.ticket_id == ticket_id)).scalar_one_or_none()
        if t is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"工单 {ticket_id} 不存在")
        t.resolution = body.content
        if t.status == TicketStatus.open:
            t.status = TicketStatus.processing
        db.commit()
        return ok({"ticket_id": ticket_id, "resolution": body.content})

    @protected.post("/tickets/{ticket_id}/escalate")
    def escalate_ticket(ticket_id: str, db: Session = Depends(get_db),
                        user: dict = Depends(require_permission("ticket", "escalate"))):
        t = db.execute(select(Ticket).where(Ticket.ticket_id == ticket_id)).scalar_one_or_none()
        if t is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"工单 {ticket_id} 不存在")
        audit_security(db, SecurityAction.ticket_escalate, "ticket", operator=user, resource_id=ticket_id)
        db.commit()
        return ok({"ticket_id": ticket_id, "escalated": True})

    # ================= 售后问答（SSE） =================
    @protected.post("/chat")
    def chat(body: ChatRequest, db: Session = Depends(get_db),
             _: dict = Depends(require_permission("ticket", "read"))):
        result = chat_answer(body.message, db)

        def gen():
            for token in [result["answer"][i:i + 12] for i in range(0, len(result["answer"]), 12)]:
                yield "event: delta\n"
                yield f"data: {json.dumps({'content': token}, ensure_ascii=False)}\n\n"
            yield "event: citations\n"
            yield f"data: {json.dumps({'sources': result['sources']}, ensure_ascii=False)}\n\n"
            yield "event: done\n"
            yield f"data: {json.dumps({'message': '完成'}, ensure_ascii=False)}\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    # ================= Agent 对话（SSE 流式 + 工具调用） =================
    @protected.post("/v1/chat")
    async def v1_chat(body: ChatRequest, db: Session = Depends(get_db),
                      user: dict = Depends(get_current_user)):
        """Agent 流式对话：走 LLM → 工具调用 → 审批门，逐事件 SSE 返回（会话落库，按用户隔离）。"""
        agent = build_streaming_agent(persona=user["role"])

        async def gen():
            async for frame in agent.stream_turn(db, user, body.message, body.session_id or "default"):
                yield frame

        return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)

    @protected.post("/v1/chat/approve")
    def approve_chat_gate(body: ApprovalDecisionRequest, db: Session = Depends(get_db),
                          user: dict = Depends(get_current_user)):
        """审批流式对话里挂起的审批门（approve/reject/abandon）。"""
        if user["role"] not in (UserRole.agent.value, UserRole.admin.value):
            raise ApiError(403, ErrorCode.FORBIDDEN.value, "仅客服/管理员可审批")
        result = ApprovalManager().decide(db, {
            "gate_id": body.gate_id, "decision": body.decision,
            "approver": {"sub": user["sub"], "role": user["role"]}, "note": body.note,
        })
        if result.get("error"):
            raise ApiError(422, ErrorCode.VALIDATION_ERROR.value, result["error"])
        return ok(result)

    @protected.post("/v1/chat/resume")
    async def v1_chat_resume(body: ChatResumeRequest, db: Session = Depends(get_db),
                             user: dict = Depends(get_current_user)):
        """审批通过后，按 session_id 从落库状态续跑流式（不自动重试）。"""
        agent = build_streaming_agent(persona=user["role"])

        async def gen():
            async for frame in agent.resume_stream(db, user, body.session_id):
                yield frame

        return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)

    # ================= 会话历史（列表 / 消息 / 删除，按用户隔离） =================
    @protected.get("/v1/chat/sessions")
    def list_chat_sessions(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
        """当前用户的会话列表（最近在前），标题取第一条用户消息（否则用摘要）。"""
        rows = db.execute(
            select(AgentSession)
            .where(AgentSession.user_id == user["sub"])
            .order_by(AgentSession.started_at.desc())
        ).scalars().all()

        def _title(s: AgentSession) -> str:
            if s.summary:
                return s.summary
            first = db.execute(
                select(AgentMessage)
                .where(AgentMessage.session_id == s.id, AgentMessage.role == MessageRole.user)
                .order_by(AgentMessage.seq)
                .limit(1)
            ).scalars().first()
            return (first.content or "")[:30] if first and first.content else ""

        return ok({"items": [
            {"id": s.id, "session_id": s.session_id, "summary": s.summary, "title": _title(s),
             "message_count": s.message_count, "status": s.status.value,
             "started_at": s.started_at.isoformat(),
             "ended_at": s.ended_at.isoformat() if s.ended_at else None}
            for s in rows]})

    @protected.get("/v1/chat/sessions/{session_id}/messages")
    def list_chat_messages(session_id: str, db: Session = Depends(get_db),
                           user: dict = Depends(get_current_user)):
        """会话历史消息（本人或客服/管理员可读）。"""
        sess = db.execute(select(AgentSession).where(
            AgentSession.session_id == session_id)).scalar_one_or_none()
        if sess is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, "会话不存在")
        if sess.user_id != user["sub"] and user["role"] not in (UserRole.agent.value, UserRole.admin.value):
            raise ApiError(403, ErrorCode.FORBIDDEN.value, "无权读取该会话")
        msgs = db.execute(select(AgentMessage).where(
            AgentMessage.session_id == sess.id).order_by(AgentMessage.seq)).scalars().all()
        return ok({"items": [
            {"seq": m.seq, "role": m.role.value, "content": m.content, "tool_name": m.tool_name}
            for m in msgs]})

    @protected.delete("/v1/chat/sessions/{session_id}")
    def delete_chat_session(session_id: str, db: Session = Depends(get_db),
                            user: dict = Depends(get_current_user)):
        """删除会话（仅本人）。"""
        sess = db.execute(select(AgentSession).where(
            AgentSession.session_id == session_id)).scalar_one_or_none()
        if sess is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, "会话不存在")
        if sess.user_id != user["sub"]:
            raise ApiError(403, ErrorCode.FORBIDDEN.value, "无权删除该会话")
        db.delete(sess)
        db.commit()
        return ok({"deleted": session_id})

    # ================= 异步任务 =================
    @protected.get("/tasks/{task_id}")
    def get_task_status(task_id: str, db: Session = Depends(get_db), _: dict = Depends(get_current_user)):
        result = async_tasks.get_task(_factory(db), task_id)
        return ok(_unwrap(result))

    # ================= 多模态识别（上传 / 人工复核） =================
    @protected.post("/vision/upload")
    async def vision_upload(file: UploadFile = File(...), db: Session = Depends(get_db),
                            user: dict = Depends(require_permission("product", "read"))):
        content = await file.read()
        try:
            file_type = validate_and_route(file.filename or "", content, max_size=MAX_UPLOAD_SIZE)
        except UnsupportedFormatError as e:
            raise ApiError(422, ErrorCode.VALIDATION_ERROR.value, str(e))
        except OversizeError as e:
            raise ApiError(422, ErrorCode.VALIDATION_ERROR.value, str(e))

        path = save_upload(content, file.filename or "upload")
        content_hash = hashlib.sha256(content).hexdigest()
        factory = _factory(db)
        executor = async_tasks.CeleryExecutor() if CELERY_ENABLED else async_tasks.InProcessExecutor(factory)
        result = async_tasks.submit(
            factory, executor, "vision_recognize",
            {"file_path": path, "file_type": file_type, "original_name": file.filename, "uploaded_by": user["sub"]},
            idempotency_key=f"vision:{content_hash}",
        )
        return ok(_unwrap(result))

    @protected.post("/vision/tasks/{task_id}/review")
    def vision_review(task_id: str, body: VisionReviewRequest, db: Session = Depends(get_db),
                      user: dict = Depends(get_current_user)):
        if user["role"] not in (UserRole.agent.value, UserRole.admin.value):
            raise ApiError(403, ErrorCode.FORBIDDEN.value, "仅客服/管理员可人工复核识别结果")
        result = review_recognition(db, task_id, body.corrections, user["sub"])
        return ok(_unwrap(result))

    # ================= 临时提权（break-glass） =================
    @protected.post("/auth/breakglass")
    def breakglass_open(body: BreakGlassRequest, db: Session = Depends(get_db),
                        user: dict = Depends(get_current_user)):
        result = open_breakglass(db, user["sub"], body.reason, ttl=BREAKGLASS_TTL, granted_by=user["sub"])
        return ok(_unwrap(result))

    @protected.get("/auth/breakglass")
    def breakglass_status(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
        grant = get_active_breakglass(db, user["sub"])
        return ok({"active": grant is not None, "expires_at": grant.expires_at.isoformat() if grant else None})

    # ================= 管理后台（admin）：知识库 + LLM 审计 =================
    @protected.get("/admin/knowledge")
    def list_knowledge(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
        _require_admin(user)
        rows = db.execute(select(KnowledgeSource).order_by(KnowledgeSource.id.desc()).limit(100)).scalars().all()
        return ok({"items": [
            {"id": k.id, "source_id": k.source_id, "type": k.type.value, "title": k.title,
             "collection": k.collection, "status": k.status.value, "embedding_count": k.embedding_count}
            for k in rows]})

    @protected.post("/admin/knowledge")
    def create_knowledge(body: KnowledgeCreate, db: Session = Depends(get_db),
                         user: dict = Depends(get_current_user)):
        _require_admin(user)
        exists = db.execute(select(KnowledgeSource).where(
            KnowledgeSource.source_id == body.source_id)).scalar_one_or_none()
        if exists is not None:
            raise ApiError(422, ErrorCode.VALIDATION_ERROR.value, "source_id 已存在")
        k = KnowledgeSource(source_id=body.source_id, type=KnowledgeType(body.type), title=body.title,
                            collection=body.collection, source_path=body.source_path,
                            status=KnowledgeStatus.pending)
        db.add(k)
        db.commit()
        db.refresh(k)
        return ok({"id": k.id, "source_id": k.source_id, "status": k.status.value}, message="created")

    @protected.delete("/admin/knowledge/{knowledge_id}")
    def delete_knowledge(knowledge_id: int, db: Session = Depends(get_db),
                         user: dict = Depends(get_current_user)):
        _require_admin(user)
        k = db.get(KnowledgeSource, knowledge_id)
        if k is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, f"知识源 {knowledge_id} 不存在")
        db.delete(k)
        db.commit()
        return ok({"deleted_id": knowledge_id})

    @protected.post("/admin/knowledge/rebuild")
    def rebuild_knowledge_index(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
        """强制重建向量索引（FAQ/售后政策/商品知识），并回写 knowledge_sources 状态。"""
        _require_admin(user)
        counts = rebuild_knowledge(db)
        return ok({"collections": counts}, message="rebuilt")

    @protected.get("/admin/llm-interactions")
    def list_llm_interactions(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
        _require_admin(user)
        rows = db.execute(select(LLMInteraction).order_by(LLMInteraction.id.desc()).limit(100)).scalars().all()
        return ok({"items": [
            {"id": it.id, "interaction_id": it.interaction_id, "model": it.model, "provider": it.provider,
             "status": it.status.value, "total_tokens": it.total_tokens, "cost_usd": float(it.cost_usd),
             "created_at": it.created_at.isoformat()}
            for it in rows]})

    # ================= 工单放弃审批 =================
    @protected.post("/tickets/{ticket_id}/abandon")
    def abandon_ticket(ticket_id: str, db: Session = Depends(get_db),
                       user: dict = Depends(require_permission("ticket", "refund"))):
        result = abandon_refund(db, ticket_id, user)
        data = _unwrap(result)
        db.commit()
        return ok(data)

    # ================= 会话转人工 =================
    @protected.post("/v1/chat/handoff")
    def chat_handoff(body: ChatResumeRequest, db: Session = Depends(get_db),
                     user: dict = Depends(get_current_user)):
        sess = db.execute(select(AgentSession).where(
            AgentSession.session_id == body.session_id)).scalar_one_or_none()
        if sess is None:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, "会话不存在")
        if sess.user_id != user["sub"] and user["role"] not in (UserRole.agent.value, UserRole.admin.value):
            raise ApiError(403, ErrorCode.FORBIDDEN.value, "无权操作该会话")
        sess.status = SessionStatus.handoff
        db.commit()
        return ok({"session_id": body.session_id, "status": sess.status.value})

    # ================= 模型/Prompt 配置版本管理（admin） =================
    @protected.get("/admin/config")
    def list_configs(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
        _require_admin(user)
        rows = db.execute(select(ConfigVersion).order_by(ConfigVersion.id.desc())).scalars().all()
        latest = {}
        for r in rows:
            if r.config_key not in latest:
                latest[r.config_key] = r
        return ok({"items": [
            {"key": r.config_key, "version": r.version, "value": r.value,
             "changed_by": r.changed_by, "change_note": r.change_note,
             "created_at": r.created_at.isoformat()}
            for r in latest.values()]})

    @protected.post("/admin/config")
    def set_config(body: ConfigSetRequest, db: Session = Depends(get_db),
                   user: dict = Depends(get_current_user)):
        _require_admin(user)
        result = _config_manager.set(db, body.key, body.value,
                                     changed_by=str(user["sub"]), note=body.note or "")
        return ok(result)

    @protected.get("/admin/config/{key}/history")
    def config_history(key: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
        _require_admin(user)
        return ok({"items": _config_manager.history(db, key)})

    @protected.post("/admin/config/{key}/rollback")
    def config_rollback(key: str, db: Session = Depends(get_db),
                        user: dict = Depends(get_current_user)):
        _require_admin(user)
        return ok(_config_manager.rollback(db, key, changed_by=str(user["sub"])))

    # ================= 运营预警（admin） =================
    @protected.get("/admin/warnings")
    def list_warnings(status: str | None = None, db: Session = Depends(get_db),
                      user: dict = Depends(get_current_user)):
        _require_admin(user)
        return ok({"items": WarningEngine().list_warnings(db, status)})

    @protected.post("/admin/warnings/{warning_id}/close")
    def close_warning(warning_id: str, db: Session = Depends(get_db),
                      user: dict = Depends(get_current_user)):
        _require_admin(user)
        result = WarningEngine().close(db, warning_id)
        if "error" in result:
            raise ApiError(404, ErrorCode.NOT_FOUND.value, result["error"])
        return ok(result)

    # ================= 定时任务（admin） =================
    @protected.get("/admin/jobs")
    def list_jobs(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
        _require_admin(user)
        rows = db.execute(select(SchedulerRun).order_by(SchedulerRun.id.desc()).limit(50)).scalars().all()
        return ok({"items": [{"job_name": r.job_name, "status": r.status.value,
                              "error": r.error, "ran_at": r.ran_at.isoformat()} for r in rows]})

    @protected.post("/admin/jobs/{job_name}/run")
    def trigger_job(job_name: str, db: Session = Depends(get_db),
                    user: dict = Depends(get_current_user)):
        _require_admin(user)
        result = run_job(_factory(db), job_name, force=True)
        return ok(_unwrap(result), message="triggered")

    # ================= 数据导入导出（admin） =================
    @protected.post("/admin/import/products")
    def import_products(file: UploadFile = File(...), db: Session = Depends(get_db),
                        user: dict = Depends(get_current_user)):
        _require_admin(user)
        content = file.file.read().decode("utf-8", errors="replace")
        result = import_products_csv(db, content, operator=str(user["sub"]))
        return ok(_unwrap(result), message="imported")

    @protected.get("/admin/export/orders")
    def export_orders(fmt: str = "csv", db: Session = Depends(get_db),
                      user: dict = Depends(get_current_user)):
        _require_admin(user)
        op = str(user["sub"])
        result = export_orders_excel(db, operator=op) if fmt == "xlsx" else export_orders_csv(db, operator=op)
        data = _unwrap(result)
        media = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                 if fmt == "xlsx" else "text/csv")
        return Response(content=data["content"], media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="{data["filename"]}"'})

    @protected.get("/admin/export/products")
    def export_products(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
        _require_admin(user)
        data = _unwrap(export_products_csv(db, operator=str(user["sub"])))
        return Response(content=data["content"], media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{data["filename"]}"'})

    app.include_router(public)
    app.include_router(protected)
    return app


app = create_app()
