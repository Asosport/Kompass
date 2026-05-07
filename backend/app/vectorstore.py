from __future__ import annotations

from typing import Any


class InMemoryVectorStore:
    """Simple in-memory vector store placeholder for scaffolding."""

    def __init__(self) -> None:
        self._items: list[dict[str, Any]] = []

    async def upsert(self, *, item_id: str, payload: dict[str, Any], vector: list[float]) -> None:
        self._items = [item for item in self._items if item["id"] != item_id]
        self._items.append({"id": item_id, "payload": payload, "vector": vector})

    async def search(self, *, _query_vector: list[float], limit: int = 3) -> list[dict[str, Any]]:
        # Placeholder ranking: return latest inserted items.
        return list(reversed(self._items))[:limit]

