"""Security middleware: Host/Origin allowlist, one remote owner, CSRF token, JSON enforcement."""

from __future__ import annotations

import secrets
from urllib.parse import urlparse

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from dsa_coach.remote import RemoteAccess, request_scope

MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


# A proxy adds these. Tailscale Serve sets the login itself and removes a fake one.
LOGIN_HEADER = "tailscale-user-login"
FUNNEL_HEADER = "tailscale-funnel-request"
PROXY_HEADERS = ("x-forwarded-for", "x-forwarded-host", LOGIN_HEADER, FUNNEL_HEADER)


def generate_csrf_token() -> str:
    """Generate a high-entropy per-launch CSRF token."""
    return secrets.token_urlsafe(32)


def _extract_hostname(host_header: str) -> str:
    """Extract lowercase hostname without port from a Host header."""
    raw = host_header.strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        # IPv6 literal like [::1]:8000
        end = raw.find("]")
        return raw[1:end] if end != -1 else raw
    return raw.split(":", 1)[0]


def _is_allowed_origin(origin: str, allowed_hosts: frozenset[str]) -> bool:
    """Allow only an origin with one of these host names, on any port."""
    parsed = urlparse(origin)
    if parsed.scheme not in ("http", "https"):
        return False
    hostname = (parsed.hostname or "").lower()
    return hostname in allowed_hosts


class LocalSecurityMiddleware(BaseHTTPMiddleware):
    """Defend a localhost-only app against DNS rebinding and cross-site POST/CSRF.

    With ``remote``, one more host is open, only for its owner's Tailscale login.
    """

    def __init__(
        self,
        app,
        *,
        csrf_token: str,
        allow_test_host: bool = False,
        remote: RemoteAccess | None = None,
    ):
        super().__init__(app)
        self.csrf_token = csrf_token
        self.remote = remote
        self.allowed_hosts = (
            LOCAL_HOSTS | frozenset({"testserver"}) if allow_test_host else LOCAL_HOSTS
        )

    def _is_owner(self, request: Request, hostname: str) -> bool:
        """True for the owner's own device on the private network."""
        login = request.headers.get(LOGIN_HEADER, "").lower()
        return (
            self.remote is not None
            and hostname == self.remote.host.lower()
            and login == self.remote.user.lower()
            and FUNNEL_HEADER not in request.headers
        )

    async def dispatch(self, request: Request, call_next) -> Response:
        # 1. Host header check (blocks DNS rebinding)
        host_header = request.headers.get("host", "")
        hostname = _extract_hostname(host_header)
        is_remote = hostname not in self.allowed_hosts or any(
            name in request.headers for name in PROXY_HEADERS
        )
        if is_remote and not self._is_owner(request, hostname):
            return JSONResponse(
                status_code=403,
                content={"detail": "Forbidden host header"},
            )

        # 2. Origin header check (when browser sends Origin, must be this app)
        origins = frozenset({hostname}) if is_remote else self.allowed_hosts
        origin = request.headers.get("origin")
        if origin and not _is_allowed_origin(origin, origins):
            return JSONResponse(
                status_code=403,
                content={"detail": "Forbidden origin"},
            )

        # 3. Mutating /api/* checks: CSRF token + JSON Content-Type
        path = request.url.path
        method = request.method.upper()
        if path.startswith("/api/") and method in MUTATING_METHODS:
            token = request.headers.get("x-coach-token", "")
            if not token or not secrets.compare_digest(token, self.csrf_token):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Missing or invalid X-Coach-Token"},
                )

            content_length = request.headers.get("content-length")
            has_body = content_length not in (None, "", "0")
            content_type = (request.headers.get("content-type") or "").lower()
            if has_body and "application/json" not in content_type:
                return JSONResponse(
                    status_code=415,
                    content={"detail": "Content-Type must be application/json"},
                )

        with request_scope(is_remote):
            response = await call_next(request)
        # Prevent MIME sniffing & clickjacking on API/UI responses.
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        return response
