"""Serve the MCP tools over HTTP, for a hosted server that people add by URL."""

import json
import time
from collections import defaultdict, deque
from collections.abc import Mapping

from mcp.server.transport_security import TransportSecuritySettings
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from mumbai_local_mcp.server import mcp

MCP_PATH = "/mcp"
REQUESTS_PER_MINUTE = 60
_WINDOW_SECONDS = 60.0
_HOSTS_VAR = "MUMBAI_LOCAL_ALLOWED_HOSTS"
# Render gives each web service this variable with its public host name.
_RENDER_HOST_VAR = "RENDER_EXTERNAL_HOSTNAME"


def create_app(hosts: list[str]) -> ASGIApp:
    """Return the web app.

    Each request is complete in itself, so the server keeps no sessions.
    If hosts is not empty, the app refuses a request for a different host name.
    """
    security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts)
        if hosts
        else None
    )
    app = mcp.streamable_http_app(
        streamable_http_path=MCP_PATH,
        json_response=True,
        stateless_http=True,
        transport_security=security,
        host="0.0.0.0",
    )
    return RateLimit(app)


def allowed_hosts(environment: Mapping[str, str]) -> list[str]:
    """Return the host names that the environment variables give."""
    names = [*environment.get(_HOSTS_VAR, "").split(","), environment.get(_RENDER_HOST_VAR, "")]
    return [name.strip() for name in names if name.strip()]


class RateLimit:
    """Refuse MCP requests when one address sends too many in a minute.

    The counts are in memory. They start again when the server starts.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.recent: defaultdict[str, deque[float]] = defaultdict(deque)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        limited = scope["type"] == "http" and scope["path"].startswith(MCP_PATH)
        if limited and not self._allow(_client_address(scope)):
            await _too_many_requests(send)
            return
        await self.app(scope, receive, send)

    def _allow(self, address: str) -> bool:
        now = _clock()
        times = self.recent[address]
        while times and times[0] <= now - _WINDOW_SECONDS:
            times.popleft()
        if len(times) >= REQUESTS_PER_MINUTE:
            return False
        times.append(now)
        # Forget addresses without recent requests, so that memory does not grow.
        for other in [key for key, value in self.recent.items() if not value]:
            del self.recent[other]
        return True


def _client_address(scope: Scope) -> str:
    # The hosting proxy puts the address of the client first in X-Forwarded-For.
    forwarded = Headers(scope=scope).get("x-forwarded-for", "")
    first = forwarded.split(",")[0].strip()
    if first:
        return first
    client = scope.get("client")
    return client[0] if client else "unknown"


async def _too_many_requests(send: Send) -> None:
    body = json.dumps({"error": "Too many requests. Wait one minute and try again."}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 429,
            "headers": [(b"content-type", b"application/json"), (b"retry-after", b"60")],
        }
    )
    await send({"type": "http.response.body", "body": body})


def _clock() -> float:
    return time.monotonic()
