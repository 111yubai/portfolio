"""向量检索 / RAG 模块。

组件：
- chunker：按段落分块（chunk_size + overlap）
- embeddings：embedding provider 抽象 + 确定性假实现 + text-embedding-v3 HTTP 实现
- keyword：纯 Python 关键词倒排索引（初筛 + 兜底）
- store：向量库抽象 + ChromaDB 实现（维度校验、自动重建）
- indexer：建索引（replace/append、幂等）
- retriever：两层检索（关键词初筛 + 向量精筛）+ 按 doc_id 聚合还原上下文
"""
from .chunker import chunk_text
from .embeddings import DeterministicEmbedding, EmbeddingError, EmbeddingProvider, HttpEmbedding
from .indexer import RAGIndexer
from .keyword import KeywordIndex
from .retriever import RAGRetriever
from .schemas import ChunkRecord, DocContext, SearchHit
from .store import ChromaStore, VectorStore

__all__ = [
    "chunk_text",
    "DeterministicEmbedding",
    "EmbeddingError",
    "EmbeddingProvider",
    "HttpEmbedding",
    "RAGIndexer",
    "KeywordIndex",
    "RAGRetriever",
    "ChunkRecord",
    "DocContext",
    "SearchHit",
    "ChromaStore",
    "VectorStore",
]
