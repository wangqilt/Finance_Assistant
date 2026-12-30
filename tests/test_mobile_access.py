from fastapi import Depends, FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

from backend.mobile import (
    CSRF_HEADER,
    CSRF_VALUE,
    MOBILE_TOKEN_HEADER,
    MobileAccess,
    host_header_allowed,
    install_access_middleware,
    lan_path_allowed,
    require_mobile_token,
)


def _client(app, host="127.0.0.1", headers=None):
    return TestClient(
        app,
        base_url=f"http://{host}:8000",
        client=(host, 50000),
        headers=headers or {},
    )


def _mini_app(access):
    app = FastAPI()
    app.state.mobile = access

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/m")
    def mobile_page():
        return PlainTextResponse("mobile")

    @app.get("/api/mobile/ping", dependencies=[Depends(require_mobile_token)])
    def ping(request: Request):
        request.app.state.mobile.touch()
        return {"status": "ok"}

    @app.post("/api/action")
    def action():
        return {"ok": True}

    install_access_middleware(app, access)
    return app


def test_token_rotate_and_fragment_url():
    access = MobileAccess(port=8123)
    old = access.token
    assert access.build_url("10.0.0.5").startswith("http://10.0.0.5:8123/m#token=")
    assert "?token=" not in access.build_url("10.0.0.5")
    access.rotate()
    assert access.verify(old) is False and access.verify(access.token) is True


def test_host_header_and_lan_path_rules():
    assert host_header_allowed("127.0.0.1:8000") and host_header_allowed("localhost:8000")
    assert host_header_allowed("10.109.168.103:8000")
    assert not host_header_allowed("evil.example") and not host_header_allowed("8.8.8.8:8000")
    assert lan_path_allowed("/m") and lan_path_allowed("/api/mobile/uploads")
    assert not lan_path_allowed("/api/inbox") and not lan_path_allowed("/api/sessions")


def test_lan_client_blocked_from_desktop_routes_but_can_open_mobile_page():
    access = MobileAccess()
    app = _mini_app(access)
    lan = _client(app, host="10.0.0.50")
    assert lan.get("/api/health").status_code == 403
    assert lan.get("/m").status_code == 200
    assert lan.get("/api/mobile/ping").status_code == 401


def test_mobile_ping_requires_token_and_touches_last_seen():
    access = MobileAccess()
    app = _mini_app(access)
    lan = _client(app, host="10.0.0.50")
    assert lan.get("/api/mobile/ping", headers={MOBILE_TOKEN_HEADER: "bad"}).status_code == 401
    r = lan.get("/api/mobile/ping", headers={MOBILE_TOKEN_HEADER: access.token})
    assert r.status_code == 200 and access.last_mobile_seen_at is not None


def test_loopback_write_requires_csrf_header_and_same_origin():
    access = MobileAccess()
    app = _mini_app(access)
    local = _client(app)
    assert local.post("/api/action").status_code == 403
    assert local.post("/api/action", headers={CSRF_HEADER: CSRF_VALUE}).status_code == 200
    bad = local.post("/api/action", headers={CSRF_HEADER: CSRF_VALUE, "Origin": "http://evil.example"})
    assert bad.status_code == 403


def test_domain_host_header_rejected():
    access = MobileAccess()
    app = _mini_app(access)
    local = _client(app)
    assert local.get("/api/health", headers={"Host": "evil.example"}).status_code == 403
