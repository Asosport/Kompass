"""Vector store for uploaded meeting documents.

Qdrant when it is reachable, an in-memory store otherwise. Every query is
scoped to one meeting id inside the store (a payload filter), not filtered
after a global top-k, so other meetings' documents can never crowd out the
current one.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Protocol

from app import embeddings
from app.config import get_settings
from app.embeddings import cosine

logger = logging.getLogger(__name__)


class VectorStore(Protocol):
    async def upsert(self, *, item_id: str, payload: dict[str, Any], vector: list[float]) -> None: ...

    async def search(
        self, *, query_vector: list[float], meeting_id: str, limit: int = 4
    ) -> list[dict[str, Any]]: ...

    async def delete_meeting(self, meeting_id: str) -> None: ...


class InMemoryVectorStore:
    """Fallback when Qdrant is not reachable (CI, dev without Docker)."""

    def __init__(self) -> None:
        self._items: dict[str, dict[str, Any]] = {}

    async def upsert(self, *, item_id: str, payload: dict[str, Any], vector: list[float]) -> None:
        self._items[item_id] = {"id": item_id, "payload": payload, "vector": vector}

    async def search(
        self, *, query_vector: list[float], meeting_id: str, limit: int = 4
    ) -> list[dict[str, Any]]:
        scored = [
            {"id": i["id"], "payload": i["payload"], "score": cosine(query_vector, i["vector"])}
            for i in self._items.values()
            if i["payload"].get("meeting_id") == meeting_id
        ]
        scored.sort(key=lambda h: h["score"], reverse=True)
        return scored[:limit]

    async def delete_meeting(self, meeting_id: str) -> None:
        self._items = {k: v for k, v in self._items.items() if v["payload"].get("meeting_id") != meeting_id}


class QdrantVectorStore:
    """Qdrant-backed store with cosine similarity search."""

    def __init__(self, host: str, port: int, collection: str) -> None:
        from qdrant_client import AsyncQdrantClient

        self._client = AsyncQdrantClient(host=host, port=port, timeout=5)
        self._collection = collection
        self._ready = False

    async def ensure_collection(self) -> None:
        if self._ready:
            return
        from qdrant_client.models import Distance, PayloadSchemaType, VectorParams

        if not await self._client.collection_exists(self._collection):
            await self._client.create_collection(
                collection_name=self._collection,
                vectors_config=VectorParams(size=embeddings.embedding_dim(), distance=Distance.COSINE),
            )
            await self._client.create_payload_index(
                collection_name=self._collection,
                field_name="meeting_id",
                field_schema=PayloadSchemaType.KEYWORD,
            )
        self._ready = True

    async def upsert(self, *, item_id: str, payload: dict[str, Any], vector: list[float]) -> None:
        from qdrant_client.models import PointStruct

        await self.ensure_collection()
        # Qdrant needs UUID or int ids; uuid5 keeps re-upserts idempotent.
        point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, item_id))
        await self._client.upsert(
            collection_name=self._collection,
            points=[PointStruct(id=point_id, vector=vector, payload={**payload, "_item_id": item_id})],
        )

    async def search(
        self, *, query_vector: list[float], meeting_id: str, limit: int = 4
    ) -> list[dict[str, Any]]:
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        await self.ensure_collection()
        result = await self._client.query_points(
            collection_name=self._collection,
            query=query_vector,
            query_filter=Filter(must=[FieldCondition(key="meeting_id", match=MatchValue(value=meeting_id))]),
            limit=limit,
            with_payload=True,
        )
        hits = []
        for point in result.points:
            payload = dict(point.payload or {})
            item_id = payload.pop("_item_id", str(point.id))
            hits.append({"id": item_id, "payload": payload, "score": point.score})
        return hits

    async def delete_meeting(self, meeting_id: str) -> None:
        from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue

        await self.ensure_collection()
        await self._client.delete(
            collection_name=self._collection,
            points_selector=FilterSelector(
                filter=Filter(must=[FieldCondition(key="meeting_id", match=MatchValue(value=meeting_id))])
            ),
        )


_store: VectorStore | None = None


async def get_vector_store() -> VectorStore:
    """Return the shared store, connecting to Qdrant on first use.

    Falls back to the in-memory store when Qdrant is not reachable, so the
    app keeps working without Docker.
    """
    global _store
    if _store is not None:
        return _store

    settings = get_settings()
    try:
        candidate = QdrantVectorStore(
            host=settings.qdrant_host,
            port=settings.qdrant_port,
            # One collection per embedding backend: their vectors are incompatible.
            collection=f"{settings.qdrant_collection}_{embeddings.active_backend()}",
        )
        await candidate.ensure_collection()
        _store = candidate
        logger.info("Connected to Qdrant at %s:%s.", settings.qdrant_host, settings.qdrant_port)
    except Exception as exc:  # noqa: BLE001 - any connection/HTTP failure means "no Qdrant"
        logger.warning(
            "Qdrant not reachable at %s:%s (%s). Using the in-memory vector store.",
            settings.qdrant_host,
            settings.qdrant_port,
            type(exc).__name__,
        )
        _store = InMemoryVectorStore()
    return _store


def reset_vector_store_for_tests(store: VectorStore | None = None) -> None:
    global _store
    _store = store
