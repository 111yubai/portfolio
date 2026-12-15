"""向量库抽象 + ChromaDB 实现。

ChromaDB 集合：name=knowledge，space=cosine，metadata 记录 dimension。
维度不匹配（换模型）时自动删除并重建集合，禁止静默错存。
"""
from __future__ import annotations

from typing import Dict, List, Optional

from .schemas import ChunkRecord, chunk_id


class VectorStore:
    """向量库接口。"""

    def ensure_collection(self, dimension: int) -> None: ...
    def upsert(self, records: List[ChunkRecord], embeddings: List[List[float]]) -> None: ...
    def delete_by_doc(self, doc_id: str) -> None: ...
    def get_embeddings(self, ids: List[str]) -> Dict[str, List[float]]: ...
    def get_doc_chunks(self, doc_id: str) -> List[ChunkRecord]: ...
    def count(self) -> int: ...
    def count_by_doc(self, doc_id: str) -> int: ...
    @property
    def dimension(self) -> int: ...


class ChromaStore(VectorStore):
    def __init__(
        self,
        collection_name: str = "knowledge",
        client=None,
        persist_dir: Optional[str] = None,
    ):
        if client is not None:
            self._client = client
        else:
            import chromadb  # 惰性导入

            self._client = (
                chromadb.PersistentClient(path=persist_dir) if persist_dir else chromadb.Client()
            )
        self._collection_name = collection_name
        self._collection = None
        self._dimension: Optional[int] = None

    def ensure_collection(self, dimension: int) -> None:
        self._dimension = dimension
        names = [c.name for c in self._client.list_collections()]
        if self._collection_name in names:
            col = self._client.get_collection(self._collection_name)
            stored = int((col.metadata or {}).get("dimension", dimension))
            if stored != dimension:
                self._client.delete_collection(self._collection_name)
                col = self._create(dimension)
        else:
            col = self._create(dimension)
        self._collection = col

    def _create(self, dimension: int):
        return self._client.create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine", "dimension": str(dimension)},
        )

    @property
    def dimension(self) -> int:
        return self._dimension

    def upsert(self, records: List[ChunkRecord], embeddings: List[List[float]]) -> None:
        if not records:
            return
        ids = [chunk_id(r.doc_id, r.chunk_index) for r in records]
        documents = [r.text for r in records]
        metadatas = [
            {"doc_id": r.doc_id, "chunk_index": r.chunk_index, "title": r.title, "source": r.source, **r.metadata}
            for r in records
        ]
        # upsert 幂等：同 ID 覆盖写入，不产生重复
        self._collection.upsert(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)

    def query(self, query_embedding: List[float], top_k: int = 5) -> List[dict]:
        """按向量检索 top_k 条，返回 [{id, text, metadata, distance}]。"""
        res = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            include=["documents", "metadatas", "distances"],
        )
        ids = res.get("ids", [[]])[0]
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        dists = res.get("distances", [[]])[0]
        return [
            {"id": i, "text": d, "metadata": m or {}, "distance": float(dist)}
            for i, d, m, dist in zip(ids, docs, metas, dists)
        ]

    def delete_by_doc(self, doc_id: str) -> None:
        self._collection.delete(where={"doc_id": doc_id})

    def get_embeddings(self, ids: List[str]) -> Dict[str, List[float]]:
        if not ids:
            return {}
        res = self._collection.get(ids=ids, include=["embeddings"])
        return {
            cid: emb
            for cid, emb in zip(res["ids"], res["embeddings"])
            if emb is not None
        }

    def get_doc_chunks(self, doc_id: str) -> List[ChunkRecord]:
        res = self._collection.get(where={"doc_id": doc_id}, include=["documents", "metadatas"])
        records = [
            ChunkRecord(
                doc_id=m["doc_id"], chunk_index=m["chunk_index"], title=m["title"],
                source=m["source"], text=doc,
            )
            for doc, m in zip(res["documents"], res["metadatas"])
        ]
        records.sort(key=lambda r: r.chunk_index)
        return records

    def get_all_chunks(self) -> List[ChunkRecord]:
        """拉取集合内全部块（用于进程重启后重建内存关键词索引）。"""
        res = self._collection.get(include=["documents", "metadatas"])
        records = [
            ChunkRecord(
                doc_id=m["doc_id"], chunk_index=m["chunk_index"], title=m["title"],
                source=m["source"], text=doc,
            )
            for doc, m in zip(res["documents"], res["metadatas"])
        ]
        records.sort(key=lambda r: (r.doc_id, r.chunk_index))
        return records

    def reset(self) -> None:
        """删除并重建集合（强制重建索引时使用）。"""
        names = [c.name for c in self._client.list_collections()]
        if self._collection_name in names:
            self._client.delete_collection(self._collection_name)
        self._collection = self._create(self._dimension)

    def count(self) -> int:
        return self._collection.count()

    def count_by_doc(self, doc_id: str) -> int:
        res = self._collection.get(where={"doc_id": doc_id}, include=["metadatas"])
        return len(res.get("ids", []))
