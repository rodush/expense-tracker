"""HTTP protections for an application that has no user accounts.

The ledger relies on a private network. These middlewares stop the browser of
someone on that network from being used by another website to reach it.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Sequence
from urllib.parse import urlsplit

from fastapi import HTTPException
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.services.upload_service import MAX_UPLOAD_SIZE_BYTES, TOO_LARGE_MESSAGE

# Room for the multipart envelope around the largest accepted statement.
MAX_REQUEST_BODY_BYTES = MAX_UPLOAD_SIZE_BYTES + 64 * 1024

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data:; object-src 'none'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
# FastAPI's interactive documentation loads its assets from a CDN.
_DOCUMENTATION_PATHS = frozenset({"/docs", "/redoc", "/docs/oauth2-redirect"})
# A Host header holding an IPv4 or bracketed IPv6 address and an optional port.
_ADDRESS_HOST = re.compile(r"(?:\[([0-9a-fA-F:.]+)\]|([0-9.]+))(?::\d+)?")


def _is_private_address(host: str) -> bool:
    match = _ADDRESS_HOST.fullmatch(host)
    if match is None:
        return False
    try:
        address = ipaddress.ip_address(match[1] or match[2])
    except ValueError:
        return False
    return address.is_private


class HostCheckMiddleware:
    """Serve private network addresses and the configured host names only.

    DNS rebinding needs a domain name that the attacker controls, so a request
    addressed to a private IP address cannot come from it.
    """

    def __init__(self, app: ASGIApp, allowed_hosts: Sequence[str]) -> None:
        self.app = app
        self.named_hosts = TrustedHostMiddleware(
            app, allowed_hosts=list(allowed_hosts), www_redirect=False
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and _is_private_address(
            Headers(scope=scope).get("host", "")
        ):
            await self.app(scope, receive, send)
            return
        await self.named_hosts(scope, receive, send)


class SecurityHeadersMiddleware:
    """Restrict what the browser may do with every response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Cross-Origin-Resource-Policy"] = "same-origin"
                if path not in _DOCUMENTATION_PATHS:
                    headers["Content-Security-Policy"] = _CONTENT_SECURITY_POLICY
                if not path.startswith("/static/"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_with_headers)


class SameOriginWritesMiddleware:
    """Refuse state-changing requests that a browser sends for another website.

    Browsers send multipart uploads cross-origin without a preflight, so CORS
    alone does not protect the ledger. Clients that are not browsers send
    neither header and are unaffected.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] not in _SAFE_METHODS
            and self._is_cross_origin(Headers(scope=scope))
        ):
            response = JSONResponse(
                {"detail": "Cross-origin requests are not allowed."}, status_code=403
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)

    @staticmethod
    def _is_cross_origin(headers: Headers) -> bool:
        fetch_site = headers.get("sec-fetch-site")
        if fetch_site is not None:
            return fetch_site not in {"same-origin", "none"}
        origin = headers.get("origin")
        return origin is not None and urlsplit(origin).netloc != headers.get("host")


class BodySizeLimitMiddleware:
    """Stop reading a request body once it exceeds what any route accepts."""

    def __init__(
        self, app: ASGIApp, max_body_bytes: int = MAX_REQUEST_BODY_BYTES
    ) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdecimal() and int(declared) > self.max_body_bytes:
            response = JSONResponse({"detail": TOO_LARGE_MESSAGE}, status_code=413)
            await response(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_body_bytes:
                raise HTTPException(413, TOO_LARGE_MESSAGE)
            return message

        await self.app(scope, limited_receive, send)
