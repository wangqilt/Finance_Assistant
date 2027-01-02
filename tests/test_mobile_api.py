from fastapi.testclient import TestClient

from backend.config import load_settings
from backend.main import create_app
from backend.mobile import CSRF_HEADER, CSRF_VALUE, MOBILE_TOKEN_HEADER
from backend.providers.openai_compat import ChatReply
from conftest import ScriptedProvider, _default_mapping_file, _make_ledger


class FakeWorker:
    def __init__(self):
        self.started = False
        self.enqueued = []

    def start(self):
        self.started = True

    def stop(self):
        pass

    def enqueue(self, item_id):
        self.enqueued.append(item_id)

    def enqueue_pending(self):
        return 0


def _settings(tmp_path, mobile_enabled):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    sheet_path = str(tmp_path / "l.xlsx").replace("\\", "/")
    mobile_section = (
        '[mobile]\nenabled = true\nhost = "0.0.0.0"\nport = 8000\n'
        if mobile_enabled
        else ""
    )
    (config_dir / "config.toml").write_text(
        f"""
[active]
profile = "deepseek"

[profiles.deepseek]
base_url = "http://h/v1"
model = "deepseek-chat"
api_key_env = "DEEPSEEK_API_KEY"
location = "cloud"

[profiles.ollama]
base_url = "http://localhost:11434/v1"
model = "qwen2.5:7b"
api_key_env = ""
location = "local"

[privacy]
mode = "cloud_text"

[sheet]
path = "{sheet_path}"
sheet_name = ""
header_row = 1

[agent]
max_turns = 8

[storage]
sessions_dir = "data/sessions"
uploads_dir = "data/uploads"
backups_dir = "data/backups"
eval_dir = "data/eval"
inbox_dir = "data/inbox"

{mobile_section}
""",
        encoding="utf-8",
    )
    (config_dir / "secrets.env").write_text("DEEPSEEK_API_KEY=test-key\n", encoding="utf-8")
    (config_dir / "column_mapping.yaml").write_text(
        _default_mapping_file(tmp_path).read_text(encoding="utf-8"), encoding="utf-8"
    )
    _make_ledger(tmp_path / "l.xlsx")
    return load_settings(tmp_path)


def _app(tmp_path, mobile_enabled=True):
    worker = FakeWorker()
    app = create_app(
        settings=_settings(tmp_path, mobile_enabled),
        provider=ScriptedProvider([ChatReply("ok", [], {})]),
        inbox_worker=worker,
    )
    return app, worker


def _lan_client(app, host="10.0.0.50"):
    return TestClient(app, base_url=f"http://{host}:8000", client=(host, 50000))


def _local_client(app):
    return TestClient(
        app,
        base_url="http://127.0.0.1:8000",
        client=("127.0.0.1", 50000),
        headers={CSRF_HEADER: CSRF_VALUE},
    )


def test_mobile_page_served_over_lan(tmp_path):
    app, _ = _app(tmp_path)
    r = _lan_client(app).get("/m")
    assert r.status_code == 200
    assert "X-Mobile-Token" in r.text and 'capture="environment"' in r.text


def test_ping_requires_token_and_updates_last_seen(tmp_path):
    app, _ = _app(tmp_path)
    lan = _lan_client(app)
    assert lan.get("/api/mobile/ping").status_code == 401
    r = lan.get("/api/mobile/ping", headers={MOBILE_TOKEN_HEADER: app.state.mobile.token})
    assert r.json()["status"] == "ok" and app.state.mobile.last_mobile_seen_at


def test_upload_creates_item_saves_file_and_enqueues(tmp_path):
    app, worker = _app(tmp_path)
    lan = _lan_client(app)
    r = lan.post("/api/mobile/uploads",
                 headers={MOBILE_TOKEN_HEADER: app.state.mobile.token},
                 files={"file": ("发票.jpg", b"fake-bytes", "image/jpeg")})
    data = r.json()
    assert r.status_code == 200 and data["status"] == "uploaded"
    item_id = data["item_id"]
    assert (tmp_path / "data/uploads" / f"{item_id}.jpg").exists()
    assert app.state.inbox.get(item_id).original_filename == "发票.jpg"
    assert worker.enqueued == [item_id]
    status = lan.get(f"/api/mobile/items/{item_id}", headers={MOBILE_TOKEN_HEADER: app.state.mobile.token}).json()
    assert status == {"id": item_id, "status": "uploaded", "error": None}


def test_upload_rejects_bad_suffix_and_oversize(tmp_path, monkeypatch):
    app, _ = _app(tmp_path)
    lan = _lan_client(app)
    headers = {MOBILE_TOKEN_HEADER: app.state.mobile.token}
    bad = lan.post("/api/mobile/uploads", headers=headers,
                   files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 400
    monkeypatch.setattr("backend.main.MAX_UPLOAD_BYTES", 3)
    big = lan.post("/api/mobile/uploads", headers=headers,
                   files={"file": ("big.jpg", b"12345", "image/jpeg")})
    assert big.status_code == 413


def test_link_uses_fragment_token_and_candidates(tmp_path, monkeypatch):
    app, _ = _app(tmp_path)
    monkeypatch.setattr("backend.main.get_lan_candidates", lambda: ["10.0.0.5", "192.168.1.5"])
    local = _local_client(app)
    data = local.get("/api/mobile/link", params={"ip": "192.168.1.5"}).json()
    assert data["lan_ip"] == "192.168.1.5" and data["candidates"] == ["10.0.0.5", "192.168.1.5"]
    assert data["url"].startswith("http://192.168.1.5:8000/m#token=")
    assert "?token=" not in data["url"]


def test_qr_svg(tmp_path, monkeypatch):
    app, _ = _app(tmp_path)
    monkeypatch.setattr("backend.main.get_lan_candidates", lambda: ["10.0.0.5"])
    r = _local_client(app).get("/api/mobile/qr.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert "<svg" in r.text


def test_rotate_invalidates_old_token(tmp_path):
    app, _ = _app(tmp_path)
    old = app.state.mobile.token
    local = _local_client(app)
    assert local.post("/api/mobile/token/rotate").status_code == 200
    lan = _lan_client(app)
    assert lan.get("/api/mobile/ping", headers={MOBILE_TOKEN_HEADER: old}).status_code == 401
    assert lan.get("/api/mobile/ping", headers={MOBILE_TOKEN_HEADER: app.state.mobile.token}).status_code == 200


def test_mobile_routes_absent_when_disabled(tmp_path):
    app, _ = _app(tmp_path, mobile_enabled=False)
    assert TestClient(app).get("/m").status_code == 404


def test_disabling_mobile_does_not_start_old_uploads(tmp_path):
    app, worker = _app(tmp_path, mobile_enabled=False)
    with TestClient(app):
        assert not worker.started


def test_switch_changes_model_for_subsequent_inbox_jobs(tmp_path, monkeypatch):
    original = ScriptedProvider([ChatReply('{"invoice_number":"old"}')])
    local = ScriptedProvider([ChatReply('{"invoice_number":"new"}')])
    settings = _settings(tmp_path, True)
    app = create_app(settings, provider=original)
    monkeypatch.setattr("backend.main._build_provider", lambda new_settings: local)
    monkeypatch.setattr(app.state.ocr, "recognize", lambda path: ["模拟发票"])
    response = _local_client(app).post("/api/settings/profile", json={"profile": "ollama"})
    assert response.json()["profile"] == "ollama"
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    (settings.uploads_dir / "new.jpg").write_bytes(b"test")
    app.state.inbox.create("new", "new.jpg")
    app.state.inbox_worker.enqueue("new")
    assert app.state.inbox_worker.process_once()
    assert app.state.inbox.get("new").record["invoice_number"] == "new"
    assert original.calls == 0


def test_pairing_controls_are_desktop_only(tmp_path, monkeypatch):
    app, _ = _app(tmp_path)
    monkeypatch.setattr("backend.main.get_lan_candidates", lambda: ["10.0.0.5"])
    lan = _lan_client(app)
    assert lan.get("/api/mobile/link").status_code == 403
    assert lan.get("/api/mobile/qr.svg").status_code == 403
    assert lan.post("/api/mobile/token/rotate").status_code == 403
    app.state.mobile.touch()
    assert _local_client(app).post("/api/mobile/token/rotate").status_code == 200
    assert app.state.mobile.last_mobile_seen_at is None
