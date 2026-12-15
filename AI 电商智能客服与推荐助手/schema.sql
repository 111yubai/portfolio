-- ============================================================================
-- AI 电商智能客服与推荐助手 — 关系库 Schema（MySQL 8.0.13+ 规范，开发用 SQLite 映射）
-- 存储图例：R=关系库(MySQL/SQLite)  V=向量库(ChromaDB)  J=JSON 配置文件
-- SQLite 开发映射：ENUM→TEXT+CHECK；JSON→TEXT；TIMESTAMP→TEXT(DATETIME)；
--                  TINYINT(1)→INTEGER；BIGINT UNSIGNED→INTEGER；DECIMAL→NUMERIC
-- ============================================================================

SET NAMES utf8mb4;

-- ============================================================================
-- ① 业务实体表（全部 R）
-- ============================================================================

CREATE TABLE users (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    username      VARCHAR(64)  NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    email         VARCHAR(128) NULL,
    phone         VARCHAR(32)  NULL,
    role          ENUM('customer','agent','admin') NOT NULL DEFAULT 'customer',
    display_name  VARCHAR(128) NULL,
    avatar_url    VARCHAR(512) NULL,
    status        ENUM('active','disabled','deleted') NOT NULL DEFAULT 'active',
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_users_username (username),
    UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB COMMENT='账号';

CREATE TABLE categories (
    id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    parent_id  BIGINT UNSIGNED NULL,
    name       VARCHAR(128) NOT NULL,
    slug       VARCHAR(128) NOT NULL,
    sort_order INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_categories_slug (slug),
    CONSTRAINT fk_categories_parent FOREIGN KEY (parent_id) REFERENCES categories(id)
) ENGINE=InnoDB COMMENT='商品类目';

CREATE TABLE products (
    id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    category_id    BIGINT UNSIGNED NOT NULL,
    name           VARCHAR(256) NOT NULL,
    description    TEXT NULL,
    price          DECIMAL(10,2) NOT NULL,
    original_price DECIMAL(10,2) NULL,
    stock_quantity INT NOT NULL DEFAULT 0,
    sku            VARCHAR(64) NOT NULL,
    tags           JSON NOT NULL DEFAULT (JSON_ARRAY()),
    specs          JSON NULL,
    images         JSON NOT NULL DEFAULT (JSON_ARRAY()),
    status         ENUM('on_sale','off_sale','deleted') NOT NULL DEFAULT 'off_sale',
    rating_avg     DECIMAL(2,1) NOT NULL DEFAULT 0.0,
    sales_count    INT NOT NULL DEFAULT 0,
    vector_id      VARCHAR(64) NULL,
    created_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_products_sku (sku),
    CONSTRAINT fk_products_category FOREIGN KEY (category_id) REFERENCES categories(id)
) ENGINE=InnoDB COMMENT='商品（含类目/价格/库存/标签）';

CREATE TABLE orders (
    id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_no          VARCHAR(32) NOT NULL,
    user_id           BIGINT UNSIGNED NOT NULL,
    status            ENUM('pending','paid','shipped','delivered','refunding','cancelled','completed') NOT NULL DEFAULT 'pending',
    pre_refund_status ENUM('paid','shipped','delivered') NULL,
    total_amount      DECIMAL(12,2) NOT NULL DEFAULT 0.00,
    pay_amount        DECIMAL(12,2) NOT NULL DEFAULT 0.00,
    payment_method    ENUM('alipay','wechat','card','cod','none') NOT NULL DEFAULT 'none',
    payment_txn_id    VARCHAR(64) NULL,
    logistics_company VARCHAR(64) NULL,
    tracking_no       VARCHAR(64) NULL,
    logistics_status  ENUM('not_shipped','in_transit','out_for_delivery','delivered','returning','returned','exception') NOT NULL DEFAULT 'not_shipped',
    receiver_name     VARCHAR(64) NULL,
    receiver_phone    VARCHAR(32) NULL,
    receiver_address  VARCHAR(512) NULL,
    paid_at           TIMESTAMP NULL,
    shipped_at        TIMESTAMP NULL,
    delivered_at      TIMESTAMP NULL,
    completed_at      TIMESTAMP NULL,
    cancelled_at      TIMESTAMP NULL,
    remark            TEXT NULL,
    extra             JSON NULL,
    created_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_orders_order_no (order_no),
    UNIQUE KEY uq_orders_payment_txn (payment_txn_id),
    CONSTRAINT fk_orders_user FOREIGN KEY (user_id) REFERENCES users(id)
) ENGINE=InnoDB COMMENT='订单（含状态/物流）';

CREATE TABLE order_items (
    id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_id     BIGINT UNSIGNED NOT NULL,
    product_id   BIGINT UNSIGNED NOT NULL,
    product_name VARCHAR(256) NOT NULL,
    sku          VARCHAR(64) NOT NULL,
    unit_price   DECIMAL(10,2) NOT NULL,
    quantity     INT NOT NULL DEFAULT 1,
    subtotal     DECIMAL(12,2) NOT NULL,
    created_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_order_items_sku (order_id, sku),
    CONSTRAINT fk_order_items_order FOREIGN KEY (order_id) REFERENCES orders(id),
    CONSTRAINT fk_order_items_product FOREIGN KEY (product_id) REFERENCES products(id)
) ENGINE=InnoDB COMMENT='订单明细';

CREATE TABLE cart_items (
    id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id    BIGINT UNSIGNED NOT NULL,
    product_id BIGINT UNSIGNED NOT NULL,
    quantity   INT NOT NULL DEFAULT 1,
    selected   TINYINT(1) NOT NULL DEFAULT 1,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_cart_items (user_id, product_id),
    CONSTRAINT fk_cart_items_user FOREIGN KEY (user_id) REFERENCES users(id),
    CONSTRAINT fk_cart_items_product FOREIGN KEY (product_id) REFERENCES products(id)
) ENGINE=InnoDB COMMENT='购物车';

CREATE TABLE reviews (
    id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_id     BIGINT UNSIGNED NULL,
    product_id   BIGINT UNSIGNED NOT NULL,
    user_id      BIGINT UNSIGNED NOT NULL,
    rating       TINYINT UNSIGNED NOT NULL DEFAULT 5,
    content      TEXT NULL,
    images       JSON NULL,
    aspects_json JSON NULL,
    sentiment    ENUM('positive','neutral','negative','mixed') NULL,
    status       ENUM('pending','published','hidden','deleted') NOT NULL DEFAULT 'published',
    created_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_reviews_order FOREIGN KEY (order_id) REFERENCES orders(id),
    CONSTRAINT fk_reviews_product FOREIGN KEY (product_id) REFERENCES products(id),
    CONSTRAINT fk_reviews_user FOREIGN KEY (user_id) REFERENCES users(id),
    CONSTRAINT chk_reviews_rating CHECK (rating BETWEEN 1 AND 5)
) ENGINE=InnoDB COMMENT='评价';

CREATE TABLE tickets (
    id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    ticket_id         VARCHAR(64) NOT NULL,
    user_id           BIGINT UNSIGNED NOT NULL,
    order_id          BIGINT UNSIGNED NULL,
    order_item_id     BIGINT UNSIGNED NULL,
    product_id        BIGINT UNSIGNED NULL,
    type              ENUM('refund','return','exchange','complaint','inquiry') NOT NULL DEFAULT 'inquiry',
    status            ENUM('open','processing','waiting_customer','resolved','closed','rejected') NOT NULL DEFAULT 'open',
    reason            VARCHAR(256) NULL,
    description       TEXT NULL,
    images            JSON NULL,
    refund_amount     DECIMAL(12,2) NULL,
    resolution        TEXT NULL,
    attributes        JSON NULL,
    assigned_agent_id BIGINT UNSIGNED NULL,
    resolved_at       TIMESTAMP NULL,
    created_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_tickets_ticket_id (ticket_id),
    CONSTRAINT fk_tickets_user FOREIGN KEY (user_id) REFERENCES users(id),
    CONSTRAINT fk_tickets_order FOREIGN KEY (order_id) REFERENCES orders(id),
    CONSTRAINT fk_tickets_order_item FOREIGN KEY (order_item_id) REFERENCES order_items(id),
    CONSTRAINT fk_tickets_product FOREIGN KEY (product_id) REFERENCES products(id),
    CONSTRAINT fk_tickets_agent FOREIGN KEY (assigned_agent_id) REFERENCES users(id)
) ENGINE=InnoDB COMMENT='售后工单（幂等键 ticket_id）';

-- ============================================================================
-- ② Agent 状态表（全部 R，记忆摘要向量镜像进 V）
-- ============================================================================

CREATE TABLE agent_sessions (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    session_id    VARCHAR(64) NOT NULL,
    user_id       BIGINT UNSIGNED NOT NULL,
    channel       ENUM('web','app','wechat','phone') NOT NULL DEFAULT 'web',
    capability    VARCHAR(32) NULL,
    status        ENUM('active','paused','closed','expired','handoff') NOT NULL DEFAULT 'active',
    summary       TEXT NULL,
    context_json  JSON NULL,
    message_count INT NOT NULL DEFAULT 0,
    total_tokens  INT NOT NULL DEFAULT 0,
    started_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ended_at      TIMESTAMP NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_agent_sessions_session_id (session_id),
    CONSTRAINT fk_agent_sessions_user FOREIGN KEY (user_id) REFERENCES users(id)
) ENGINE=InnoDB COMMENT='Agent 会话';

CREATE TABLE agent_messages (
    id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    session_id         BIGINT UNSIGNED NOT NULL,
    seq                INT NOT NULL,
    role               ENUM('system','user','assistant','tool') NOT NULL,
    content            TEXT NULL,
    content_json       JSON NULL,
    tool_name          VARCHAR(64) NULL,
    tool_args          JSON NULL,
    llm_interaction_id BIGINT UNSIGNED NULL,
    created_at         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_agent_messages_seq (session_id, seq),
    CONSTRAINT fk_agent_messages_session FOREIGN KEY (session_id) REFERENCES agent_sessions(id),
    CONSTRAINT fk_agent_messages_llm FOREIGN KEY (llm_interaction_id) REFERENCES llm_interactions(id)
) ENGINE=InnoDB COMMENT='Agent 会话消息（含 LLM 结构化输出）';

CREATE TABLE agent_memories (
    id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id          BIGINT UNSIGNED NOT NULL,
    memory_type      ENUM('preference','fact','event','constraint') NOT NULL DEFAULT 'fact',
    mem_key          VARCHAR(128) NOT NULL,
    mem_value        JSON NOT NULL,
    summary          TEXT NULL,
    importance       DECIMAL(3,2) NOT NULL DEFAULT 0.50,
    embedding_id     VARCHAR(64) NULL,
    last_accessed_at TIMESTAMP NULL,
    created_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_agent_memories (user_id, mem_key),
    CONSTRAINT fk_agent_memories_user FOREIGN KEY (user_id) REFERENCES users(id)
) ENGINE=InnoDB COMMENT='Agent 长期记忆（结构化）';

CREATE TABLE approval_gates (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    gate_id       VARCHAR(64) NOT NULL,
    session_id    BIGINT UNSIGNED NULL,
    ticket_id     VARCHAR(64) NULL,
    order_id      BIGINT UNSIGNED NULL,
    user_id       BIGINT UNSIGNED NOT NULL,
    action_type   ENUM('refund','cancel_order','return_exchange','address_change','price_adjustment','manual_override') NOT NULL,
    payload       JSON NOT NULL,
    status        ENUM('pending','approved','rejected','expired','cancelled') NOT NULL DEFAULT 'pending',
    requested_by  BIGINT UNSIGNED NOT NULL,
    approved_by   BIGINT UNSIGNED NULL,
    approver_role ENUM('customer','agent','admin') NULL,
    approval_note TEXT NULL,
    expires_at    TIMESTAMP NULL,
    decided_at    TIMESTAMP NULL,
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_approval_gates_gate_id (gate_id),
    CONSTRAINT fk_approval_gates_session FOREIGN KEY (session_id) REFERENCES agent_sessions(id),
    CONSTRAINT fk_approval_gates_order FOREIGN KEY (order_id) REFERENCES orders(id),
    CONSTRAINT fk_approval_gates_user FOREIGN KEY (user_id) REFERENCES users(id),
    CONSTRAINT fk_approval_gates_requested_by FOREIGN KEY (requested_by) REFERENCES users(id),
    CONSTRAINT fk_approval_gates_approved_by FOREIGN KEY (approved_by) REFERENCES users(id)
) ENGINE=InnoDB COMMENT='审批门（Human-in-the-loop）';

-- ============================================================================
-- ③ LLM 交互审计表（R，只追加）
-- ============================================================================

CREATE TABLE llm_interactions (
    id                      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    interaction_id          VARCHAR(64) NOT NULL,
    trace_id                VARCHAR(64) NULL,
    session_id              BIGINT UNSIGNED NULL,
    agent_id                VARCHAR(64) NULL,
    capability              VARCHAR(32) NULL,
    model                   VARCHAR(64) NOT NULL,
    provider                VARCHAR(32) NOT NULL DEFAULT 'anthropic',
    prompt_template_version VARCHAR(32) NULL,
    prompt_text             TEXT NULL,
    response_text           TEXT NULL,
    response_json           JSON NULL,
    tool_calls              JSON NULL,
    input_tokens            INT NOT NULL DEFAULT 0,
    output_tokens           INT NOT NULL DEFAULT 0,
    total_tokens            INT NOT NULL DEFAULT 0,
    latency_ms              INT NOT NULL DEFAULT 0,
    cost_usd                DECIMAL(10,6) NOT NULL DEFAULT 0.000000,
    finish_reason           VARCHAR(32) NULL,
    status                  ENUM('success','error','timeout','cancelled','rate_limited') NOT NULL DEFAULT 'success',
    error_message           TEXT NULL,
    created_at              TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_llm_interactions_interaction_id (interaction_id),
    CONSTRAINT fk_llm_interactions_session FOREIGN KEY (session_id) REFERENCES agent_sessions(id)
) ENGINE=InnoDB COMMENT='LLM 交互审计（只追加，保留 180 天）';

-- ============================================================================
-- ④ 配置知识表（知识目录在 R，知识内容在 V，Prompt/规则/权限在 J）
-- ============================================================================

CREATE TABLE knowledge_sources (
    id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    source_id       VARCHAR(64) NOT NULL,
    type            ENUM('product','faq','policy','review_insight','prompt_template') NOT NULL,
    title           VARCHAR(256) NOT NULL,
    source_path     VARCHAR(512) NULL,
    collection      VARCHAR(64) NOT NULL,
    version         INT NOT NULL DEFAULT 1,
    status          ENUM('pending','embedded','failed','disabled') NOT NULL DEFAULT 'pending',
    checksum        VARCHAR(64) NULL,
    embedding_count INT NOT NULL DEFAULT 0,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_knowledge_sources_source_id (source_id)
) ENGINE=InnoDB COMMENT='知识源目录（向量化同步状态）';

-- ============================================================================
-- ⑤ 知识图谱（关系表存储，Neo4j 可选）
-- ============================================================================

CREATE TABLE graph_nodes (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    node_key    VARCHAR(128) NOT NULL,
    node_type   ENUM('product','category','attribute') NOT NULL,
    label       VARCHAR(256) NOT NULL,
    external_id VARCHAR(64) NULL,
    properties  JSON NULL,
    created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_graph_nodes_node_key (node_key),
    KEY ix_graph_nodes_node_type (node_type),
    KEY ix_graph_nodes_external_id (external_id)
) ENGINE=InnoDB COMMENT='知识图谱节点（商品/类目/属性）';

CREATE TABLE graph_edges (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    source_id     BIGINT UNSIGNED NOT NULL,
    target_id     BIGINT UNSIGNED NOT NULL,
    relation_type ENUM('belongs_to','related','substitute') NOT NULL,
    properties    JSON NULL,
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_graph_edges (source_id, target_id, relation_type),
    KEY ix_graph_edges_source_id (source_id),
    KEY ix_graph_edges_target_id (target_id),
    KEY ix_graph_edges_relation_type (relation_type),
    CONSTRAINT fk_graph_edges_source FOREIGN KEY (source_id) REFERENCES graph_nodes(id) ON DELETE CASCADE,
    CONSTRAINT fk_graph_edges_target FOREIGN KEY (target_id) REFERENCES graph_nodes(id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='知识图谱边（属于/相关/替代）';

-- ============================================================================
-- ⑥ 导入/导出审计日志（只追加）
-- ============================================================================

CREATE TABLE audit_logs (
    id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    action     ENUM('import_products','export_orders','export_products') NOT NULL,
    entity     VARCHAR(32) NOT NULL,
    status     ENUM('success','partial','failed') NOT NULL DEFAULT 'success',
    operator   VARCHAR(64) NULL,
    detail     JSON NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY ix_audit_logs_action (action),
    KEY ix_audit_logs_created_at (created_at)
) ENGINE=InnoDB COMMENT='导入/导出审计日志（只追加）';

-- ============================================================================
-- ⑦ 安全/敏感操作审计日志（只追加，快照式，不 FK 用户）
-- ============================================================================

CREATE TABLE security_events (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    action        ENUM('login','register','refresh','refund_initiate','refund_approve','product_delete','product_update','ticket_escalate','ticket_handle','break_glass_open','break_glass_use','break_glass_revoke') NOT NULL,
    operator_id   BIGINT UNSIGNED NULL,
    operator_role VARCHAR(32) NULL,
    resource      VARCHAR(64) NOT NULL,
    resource_id   VARCHAR(64) NULL,
    detail        JSON NULL,
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY ix_security_events_action (action),
    KEY ix_security_events_operator_id (operator_id),
    KEY ix_security_events_created_at (created_at)
) ENGINE=InnoDB COMMENT='安全/敏感操作审计日志';

-- ============================================================================
-- ⑧ 后台异步任务表（幂等键 + 状态 + 重试）
-- ============================================================================

CREATE TABLE task_records (
    id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    task_id         VARCHAR(64) NOT NULL,
    idempotency_key VARCHAR(128) NOT NULL,
    task_name       VARCHAR(64) NOT NULL,
    status          ENUM('pending','running','done','failed') NOT NULL DEFAULT 'pending',
    progress        INT NOT NULL DEFAULT 0,
    payload         JSON NULL,
    result          JSON NULL,
    error           TEXT NULL,
    attempts        INT NOT NULL DEFAULT 0,
    max_retries     INT NOT NULL DEFAULT 3,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_task_records_task_id (task_id),
    UNIQUE KEY uq_task_records_idempotency_key (idempotency_key),
    KEY ix_task_records_task_name (task_name),
    KEY ix_task_records_status (status)
) ENGINE=InnoDB COMMENT='后台异步任务';

-- ============================================================================
-- ⑨ 定时任务执行记录（幂等键去重）
-- ============================================================================

CREATE TABLE scheduler_runs (
    id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    job_name        VARCHAR(64) NOT NULL,
    idempotency_key VARCHAR(128) NOT NULL,
    status          ENUM('success','failed') NOT NULL DEFAULT 'success',
    error           TEXT NULL,
    ran_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_scheduler_runs_idempotency_key (idempotency_key),
    KEY ix_scheduler_runs_job_name (job_name)
) ENGINE=InnoDB COMMENT='定时任务执行记录';

-- ============================================================================
-- ⑩ 临时提权（break-glass）授权记录
-- ============================================================================

CREATE TABLE break_glass_grants (
    id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id    BIGINT UNSIGNED NOT NULL,
    reason     VARCHAR(256) NOT NULL,
    granted_by BIGINT UNSIGNED NULL,
    started_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP NOT NULL,
    revoked_at TIMESTAMP NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY ix_break_glass_grants_user_id (user_id),
    CONSTRAINT fk_break_glass_grants_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='临时提权授权记录';

-- ============================================================================
-- ② Agent 状态补充：多步任务计划（Plan Run）
-- ============================================================================

CREATE TABLE plan_runs (
    id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    plan_id      VARCHAR(64) NOT NULL,
    session_id   VARCHAR(64) NOT NULL,
    goal         TEXT NOT NULL,
    steps        JSON NOT NULL,
    status       VARCHAR(32) NOT NULL DEFAULT 'running',
    current_step INT NOT NULL DEFAULT 0,
    error        TEXT NULL,
    retry_count  INT NOT NULL DEFAULT 0,
    created_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    completed_at TIMESTAMP NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_plan_runs_plan_id (plan_id),
    KEY ix_plan_runs_session_id (session_id),
    KEY ix_plan_runs_status (status)
) ENGINE=InnoDB COMMENT='多步任务计划';

-- ============================================================================
-- ④ 配置知识补充：配置/Prompt 版本快照
-- ============================================================================

CREATE TABLE config_versions (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    config_key  VARCHAR(128) NOT NULL,
    version     VARCHAR(32) NOT NULL,
    value       JSON NOT NULL,
    changed_by  VARCHAR(64) NULL,
    change_note TEXT NULL,
    created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_config_versions (config_key, version),
    KEY ix_config_versions_config_key (config_key)
) ENGINE=InnoDB COMMENT='配置/Prompt 版本快照';

-- ============================================================================
-- ② Agent 状态补充：站内收件箱通知
-- ============================================================================

CREATE TABLE notifications (
    id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    event_id   VARCHAR(128) NOT NULL,
    user_id    BIGINT UNSIGNED NOT NULL,
    title      VARCHAR(256) NOT NULL DEFAULT '',
    content    TEXT NULL,
    status     VARCHAR(16) NOT NULL DEFAULT 'unread',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_notifications_event_user (event_id, user_id),
    KEY ix_notifications_event_id (event_id),
    KEY ix_notifications_user_id (user_id),
    CONSTRAINT fk_notifications_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='站内收件箱通知';

-- ============================================================================
-- ① 业务实体补充：规则预警记录
-- ============================================================================

CREATE TABLE warning_logs (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    warning_id    VARCHAR(64) NOT NULL,
    product_id    VARCHAR(64) NOT NULL,
    rule_key      VARCHAR(32) NOT NULL,
    metric_value  FLOAT NOT NULL,
    threshold     FLOAT NOT NULL,
    basis         TEXT NOT NULL,
    status        VARCHAR(16) NOT NULL DEFAULT 'open',
    notify_status VARCHAR(16) NOT NULL DEFAULT 'pending',
    warn_date     VARCHAR(16) NOT NULL,
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_warning_logs (product_id, rule_key, warn_date),
    UNIQUE KEY uq_warning_logs_id (warning_id),
    KEY ix_warning_logs_product_id (product_id)
) ENGINE=InnoDB COMMENT='规则预警记录';

-- ============================================================================
-- ③ 集成审计补充：第三方集成事件（幂等 + 审计）
-- ============================================================================

CREATE TABLE integration_events (
    id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    event_key  VARCHAR(128) NOT NULL,
    source     VARCHAR(32) NOT NULL,
    operation  VARCHAR(64) NOT NULL,
    status     VARCHAR(16) NOT NULL,
    detail     JSON NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_integration_events_event_key (event_key)
) ENGINE=InnoDB COMMENT='第三方集成审计 + 幂等记录';
