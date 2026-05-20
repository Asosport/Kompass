from __future__ import annotations

import logging
import uuid
from typing import Any

from app.config import get_settings

logger = logging.getLogger(__name__)

COLLECTION_NAME = "kompass"
# Must match the embedding model used by callers.
# dedup.py uses text-embedding-3-small (1536 dims) — keep in sync.
VECTOR_SIZE = 1536


class InMemoryVectorStore:
    """Fallback when Qdrant is not reachable (CI, dev without Docker)."""

    def __init__(self) -> None:
        self._items: list[dict[str, Any]] = []

    async def upsert(self, *, item_id: str, payload: dict[str, Any], vector: list[float]) -> None:
        self._items = [i for i in self._items if i["id"] != item_id]
        self._items.append({"id": item_id, "payload": payload, "vector": vector})

    async def search(self, *, _query_vector: list[float], limit: int = 3) -> list[dict[str, Any]]:
        return [
            {"id": i["id"], "payload": i["payload"], "score": 1.0}
            for i in reversed(self._items)
        ][:limit]


class QdrantVectorStore:
    """Qdrant-backed store with cosine similarity search."""

    def __init__(self, host: str, port: int) -> None:
        from qdrant_client import AsyncQdrantClient  # noqa: PLC0415

        self._client = AsyncQdrantClient(host=host, port=port)
        self._ready = False

    async def _ensure_collection(self) -> None:
        if self._ready:
            return
        from qdrant_client.models import Distance, VectorParams  # noqa: PLC0415

        existing = await self._client.get_collections()
        names = {c.name for c in existing.collections}
        if COLLECTION_NAME not in names:
            await self._client.create_collection(
                collection_name=COLLECTION_NAME,
                vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
            )
        self._ready = True

    async def upsert(self, *, item_id: str, payload: dict[str, Any], vector: list[float]) -> None:
        from qdrant_client.models import PointStruct  # noqa: PLC0415

        await self._ensure_collection()
        # Qdrant requires UUID or unsigned-int point IDs.
        # uuid5 is deterministic, so upserting the same item_id twice overwrites cleanly.
        point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, item_id))
        await self._client.upsert(
            collection_name=COLLECTION_NAME,
            points=[
                PointStruct(
                    id=point_id,
                    vector=vector,
                    payload={**payload, "_item_id": item_id},
                )
            ],
        )

    async def search(self, *, _query_vector: list[float], limit: int = 3) -> list[dict[str, Any]]:
        await self._ensure_collection()
        results = await self._client.search(
            collection_name=COLLECTION_NAME,
            query_vector=_query_vector,
            limit=limit,
        )
        return [
            {
                "id": hit.payload.get("_item_id", str(hit.id)),
                "payload": {k: v for k, v in hit.payload.items() if k != "_item_id"},
                "score": hit.score,
            }
            for hit in results
        ]


_store: QdrantVectorStore | InMemoryVectorStore | None = None


async def get_vector_store() -> QdrantVectorStore | InMemoryVectorStore:
    """Return the shared vector store, connecting to Qdrant on first call.

    Falls back to InMemoryVectorStore when Qdrant is not reachable so the app
    stays runnable in CI and on dev machines without Docker running.
    """
    global _store
    if _store is not None:
        return _store

    settings = get_settings()
    try:
        candidate = QdrantVectorStore(host=settings.qdrant_host, port=settings.qdrant_port)
        await candidate._ensure_collection()
        _store = candidate
        logger.info("Connected to Qdrant at %s:%s.", settings.qdrant_host, settings.qdrant_port)
    except Exception:
        logger.warning(
            "Qdrant not reachable at %s:%s — falling back to InMemoryVectorStore.",
            settings.qdrant_host,
            settings.qdrant_port,
        )
        _store = InMemoryVectorStore()

    return _store
