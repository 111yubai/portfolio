#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据模型断言校验（对应 docs/数据模型-模板3.md 第 8 段测试清单）。
用法：python validate_data_model.py
退出码：0=全部通过，1=存在失败。
仅做静态解析（regex），不连接数据库。
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCHEMA = ROOT / "schema.sql"

# ---------- 期望模型（清单，编码代理交付前必须保持一致） ----------
# 四类表 → 期望的关系库表名
CATEGORIES = {
    "① 业务实体": {"users", "categories", "products", "orders", "order_items",
                   "cart_items", "reviews", "tickets"},
    "② Agent状态": {"agent_sessions", "agent_messages", "agent_memories", "approval_gates"},
    "③ LLM审计": {"llm_interactions"},
    "④ 配置知识": {"knowledge_sources"},  # 其余配置知识在 V/J
}

# 关键枚举（写全校验）
EXPECTED_ENUMS = {
    "orders": {"status": {"pending", "paid", "shipped", "delivered",
                          "refunding", "cancelled", "completed"}},
    "users": {"role": {"customer", "agent", "admin"}},
    "tickets": {"type": {"refund", "return", "exchange", "complaint", "inquiry"},
                "status": {"open", "processing", "waiting_customer",
                           "resolved", "closed", "rejected"}},
    "approval_gates": {"status": {"pending", "approved", "rejected", "expired", "cancelled"},
                       "action_type": {"refund", "cancel_order", "return_exchange",
                                       "address_change", "price_adjustment", "manual_override"}},
}

# 幂等键 → 所在表（应有 UNIQUE 约束）
IDEMPOTENCY_KEYS = ["ticket_id", "gate_id", "order_no", "session_id",
                    "interaction_id", "payment_txn_id"]

# 应进向量库、禁止在关系库建同名大字段语义表的集合
VECTOR_ONLY = {"product_knowledge", "faq_knowledge"}


def parse_schema(text):
    tables = {}  # name -> {columns:set, enum_cols:dict, fks:list, uniques:list}
    # 表块
    blocks = re.findall(r"CREATE TABLE\s+(\w+)\s*\((.*?)\)\s*ENGINE", text, re.S)
    for name, body in blocks:
        enum_cols = dict(re.findall(r"^\s*(\w+)\s+ENUM\(([^)]*)\)", body, re.M))
        fks = re.findall(r"REFERENCES\s+(\w+)\s*\(", body)
        uniques = re.findall(r"UNIQUE KEY\s+\w+\s*\(([^)]+)\)", body)
        tables[name] = {
            "enum_cols": {c: set(v.strip("' ") for v in vals.split(","))
                          for c, vals in enum_cols.items()},
            "fks": fks,
            "uniques": uniques,
        }
    return tables


def main():
    if not SCHEMA.exists():
        print(f"[FAIL] 未找到 {SCHEMA}")
        return 1
    text = SCHEMA.read_text(encoding="utf-8")
    tables = parse_schema(text)
    all_tables = set(tables.keys())
    failures = []

    def check(name, ok, detail=""):
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""))
        if not ok:
            failures.append(name)

    print("== 测试 1：4 类表齐全 ==")
    for cat, expected in CATEGORIES.items():
        missing = expected - all_tables
        check(f"{cat} 覆盖", not missing, f"缺 {missing}" if missing else "")

    print("\n== 测试 2：字段约定（枚举写全 / JSON 列）==")
    for tbl, cols in EXPECTED_ENUMS.items():
        if tbl not in tables:
            check(f"{tbl} 存在", False, "表缺失")
            continue
        for col, expect in cols.items():
            got = tables[tbl]["enum_cols"].get(col)
            check(f"{tbl}.{col} 枚举写全", got == expect,
                  f"期望 {expect} 实得 {got}")
    # JSON 列抽查（LLM 输出用 JSON 列）
    json_tables = ["products", "reviews", "agent_messages", "llm_interactions", "approval_gates"]
    for t in json_tables:
        body = re.search(rf"CREATE TABLE\s+{t}\s*\((.*?)\)\s*ENGINE", text, re.S)
        has_json = "JSON" in (body.group(1) if body else "")
        check(f"{t} 含 JSON 列", has_json)

    print("\n== 测试 3：存储归属（该进向量的进向量库）==")
    for c in VECTOR_ONLY:
        check(f"{c} 不在关系库建语义大表", c not in all_tables,
              f"关系库发现同名表 {c}，应只在 ChromaDB" if c in all_tables else "")
    # 关系库只应存 knowledge_sources 目录 + products.vector_id 指针
    check("knowledge_sources 目录在关系库", "knowledge_sources" in all_tables)

    print("\n== 测试 4：幂等键 ==")
    for key in IDEMPOTENCY_KEYS:
        # 该键必须作为某 UNIQUE KEY 的一部分出现
        found = any(key in u for u in sum((t["uniques"] for t in tables.values()), []))
        check(f"{key} 有 UNIQUE 约束", found)

    print("\n== 测试 5：外键完整（指向存在的表）==")
    for tbl, meta in tables.items():
        for target in meta["fks"]:
            check(f"{tbl} → {target}", target in all_tables,
                  f"目标表 {target} 不存在" if target not in all_tables else "")

    print("\n" + "=" * 50)
    if failures:
        print(f"结果：{len(failures)} 项失败")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("结果：全部通过 [OK]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
