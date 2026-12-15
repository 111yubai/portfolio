# 向量检索 / RAG 模块说明

AI 电商智能客服与推荐助手 —— 商品推荐召回 / 售后问答的知识检索层。

## 组件

```
app/rag/
  textutil.py    # 切词：英文 alnum token + 中文 char bigram
  chunker.py     # 按段落分块（≤2048，存储块干净不重叠）
  schemas.py     # ChunkRecord / SearchHit / DocContext / chunk_id
  embeddings.py  # EmbeddingProvider / DeterministicEmbedding / HttpEmbedding(text-embedding-v3)
  keyword.py     # 纯 Python 倒排索引（TF-IDF，初筛 + 兜底）
  store.py       # VectorStore 抽象 + ChromaStore（cosine，维度校验/自动重建）
  indexer.py     # RAGIndexer（replace/append，幂等，embedding 失败降级关键词）
  retriever.py   # RAGRetriever（两层检索 + 按 doc_id 聚合还原全文）
```

## 关键设计

1. **分块**：按段落贪心合并，每块 ≤ 2048 字符；超长段落硬切不丢内容。**存储块干净不重叠**，保证可无损聚合还原全文。
2. **overlap=200 用于 embedding 上下文**：每块 embedding 输入 = 上一块尾缀 200 字符 + 本块，提升跨块边界检索质量，同时不污染存储。
3. **两层检索**：关键词倒排初筛（TF-IDF 取 top 20 候选）→ 向量精筛（对候选算 cosine，向量命中优先）。命中块按 `doc_id` 聚合、按 `chunk_index` 排序，`"\n\n".join` 还原整篇上下文。
4. **降级链**：`query embedding 失败（无 key/超时）→ 仅关键词`；`索引 embedding 失败 → 仅建关键词索引`。全程返回 `Result`，禁止裸抛。
5. **维度自愈**：集合 metadata 记录 `dimension`，换模型维度不一致时自动 `delete_collection` 重建，禁止静默错存。
6. **幂等**：块 ID = `{doc_id}::{chunk_index:06d}`，用 `upsert` 同 ID 覆盖，重复索引不产生新数据。
7. **索引更新**：`replace`（按 doc_id 全量重建）/ `append`（chunk_index 顺延追加）。

## 使用

```python
from app.rag import ChromaStore, KeywordIndex, RAGIndexer, RAGRetriever, HttpEmbedding

store = ChromaStore(collection_name="knowledge")       # 或 persist_dir=... 持久化
kw = KeywordIndex()
emb = HttpEmbedding(model="text-embedding-v3", dimension=1024)  # 无 key 时降级关键词
indexer = RAGIndexer(store, emb, kw, chunk_size=2048, overlap=200)
retriever = RAGRetriever(store, emb, kw)

indexer.index_document("doc1", "蓝牙耳机介绍", "products/P1001", text, mode="replace")
result = retriever.retrieve_context("降噪耳机推荐", top_k=5)
# result.data = {"hits": [SearchHit(score, source, ...)], "contexts": [DocContext(full_text, ...)]}
```

## 检索结果

- `SearchHit`：`chunk_id / doc_id / chunk_index / title / source / text / score(余弦相似度或关键词分) / method(vector|keyword)` —— `source` 与 `score` 供前端引用展示。
- `DocContext`：`doc_id / title / source / full_text(跨块还原) / chunk_count / hit_chunk_indexes`。

## 测试

```bash
pytest tests/test_rag.py -q
```

覆盖：分块（≥3 块、≤2048、内容无损）、建索引（metadata 含 doc_id、chunk_index 连续）、检索（topK+分数）、空库、维度重建、降级、幂等、append、聚合还原。
