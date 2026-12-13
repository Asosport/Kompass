"""Shared-token access control.

When ``API_TOKEN`` is set, every ``/api`` route needs
``Authorization: Bearer <token>`` and the audio socket needs ``?token=<token>``
(browsers cannot set headers on WebSockets). ``/health`` stays open so load
balancers can probe it. This is deliberately simple: one team, one secret.
Per-user identity (SSO) belongs to whoever deploys Kompass for real.
"""

from __future__ import annotations

import hmac

from fastapi import Request, WebSocket
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.config import get_settings


def token_ok(supplied: str | None) -> bool:
    expected = get_settings().api_token
    if not expected:
        return True
    return supplied is not None and hmac.compare_digest(supplied.encode(), expected.encode())


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    return value.strip() if scheme.lower() == "bearer" and value else None


class TokenAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.url.path.startswith("/api") and request.method != "OPTIONS":
            if not token_ok(_bearer(request)):
                return JSONResponse(
                    {"detail": "Missing or invalid access token."},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
        return await call_next(request)


def websocket_token_ok(websocket: WebSocket) -> bool:
    return token_ok(websocket.query_params.get("token"))
