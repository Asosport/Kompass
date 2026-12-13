from __future__ import annotations

import json

from app.models import AgentEvent


def encode_sse(event: AgentEvent) -> str:
    """Serialize an AgentEvent as a Server-Sent Events frame."""
    payload: dict = {
        "source": event.source,
        "message": event.message,
        "timestamp": event.timestamp.isoformat(),
    }
    if event.data is not None:
        payload["data"] = event.data
    return f"event: {event.event}\ndata: {json.dumps(payload)}\n\n"


KEEPALIVE = ": keepalive\n\n"
