from __future__ import annotations

import ipaddress
import secrets
import socket
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

MOBILE_TOKEN_HEADER = "X-Mobile-Token"
CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "finance-assistant"


class MobileAccess:
    def __init__(self, port: int = 8000):
        self.port = port
        self.token = secrets.token_urlsafe(24)
        self.last_mobile_seen_at: str | None = None

    def rotate(self) -> str:
        self.token = secrets.token_urlsafe(24)
        self.last_mobile_seen_at = None
        return self.token

    def verify(self, token: str | None) -> bool:
        return secrets.compare_digest(token or "", self.token)

    def touch(self) -> None:
        self.last_mobile_seen_at = datetime.now().astimezone().isoformat(timespec="seconds")

    def build_url(self, host: str) -> str:
        return f"http://{host}:{self.port}/m#token={self.token}"


def normalize_client_host(host: str) -> str:
    if not host:
        return ""
    if host.startswith("::ffff:"):
        return host[len("::ffff:"):]
    return host


def is_loopback_host(host: str) -> bool:
    return normalize_client_host(host) in {"127.0.0.1", "::1"}


def _hostname_from_header(host_header: str) -> str:
    value = (host_header or "").strip()
    if value.startswith("["):
        end = value.find("]")
        return value[1:end].lower() if end > 0 else value.lower()
    if value.count(":") == 1:
        value = value.split(":", 1)[0]
    return value.lower()


def host_header_allowed(host_header: str) -> bool:
    host = _hostname_from_header(host_header)
    if not host:
        return False
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if not isinstance(address, ipaddress.IPv4Address):
        return False
    return bool(address.is_private or address.is_loopback)


def lan_path_allowed(path: str) -> bool:
    return path in {"/m", "/api/mobile/ping", "/api/mobile/uploads"} or path.startswith("/api/mobile/items/")


def install_access_middleware(app: FastAPI, access: MobileAccess) -> None:
    @app.middleware("http")
    async def access_middleware(request: Request, call_next: Any):
        if not host_header_allowed(request.headers.get("host", "")):
            return JSONResponse({"detail": "非法 Host"}, status_code=403)

        client_host = normalize_client_host(
            request.client.host if request.client is not None else ""
        )
        if is_loopback_host(client_host):
            if request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
                if request.headers.get(CSRF_HEADER) != CSRF_VALUE:
                    return JSONResponse({"detail": "缺少 CSRF 请求头"}, status_code=403)
                origin = request.headers.get("origin") or request.headers.get("referer")
                if origin:
                    hostname = urlparse(origin).hostname
                    if hostname not in {"localhost", "127.0.0.1"}:
                        return JSONResponse({"detail": "非法 Origin"}, status_code=403)
            return await call_next(request)

        if not lan_path_allowed(request.url.path):
            return JSONResponse({"detail": "禁止从局域网访问该接口"}, status_code=403)
        return await call_next(request)


def require_mobile_token(request: Request) -> None:
    access: MobileAccess | None = getattr(request.app.state, "mobile", None)
    token = request.headers.get(MOBILE_TOKEN_HEADER)
    if access is None or not access.verify(token):
        raise HTTPException(
            status_code=401,
            detail="二维码已失效，请在电脑上刷新后重新扫码",
        )


def get_lan_candidates() -> list[str]:
    candidates: list[str] = []

    default_ip: str | None = None
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("8.8.8.8", 80))
            default_ip = probe.getsockname()[0]
        finally:
            probe.close()
    except OSError:
        default_ip = None

    found: list[str] = []
    if default_ip:
        found.append(default_ip)
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            found.append(ip)
    except OSError:
        pass

    for ip in found:
        try:
            address = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if not isinstance(address, ipaddress.IPv4Address):
            continue
        if not address.is_private or address.is_loopback or address.is_link_local or address.is_unspecified:
            continue
        if ip not in candidates:
            candidates.append(ip)
    return candidates


def select_lan_ip(candidates: list[str], requested: str | None = None) -> str | None:
    if requested and requested in candidates:
        return requested
    return candidates[0] if candidates else None
