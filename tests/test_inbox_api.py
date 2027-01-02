import threading
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.config import load_settings
from backend.main import create_app
from backend.mobile import CSRF_HEADER, CSRF_VALUE
from backend.providers.openai_compat import ChatReply
from conftest import ScriptedProvider, _add_bar_chart, _default_mapping_file, _make_ledger


class FakeWorker:
    def __init__(self):
        self.enqueued = []

    def start(self):
        pass

    def stop(self):
        pass

    def enqueue(self, item_id):
        self.enqueued.append(item_id)

    def enqueue_pending(self):
        return 0


def _settings(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    sheet_path = str(tmp_path / "l.xlsx").replace("\\", "/")
    (config_dir / "config.toml").write_text(
        f"""
[active]
profile = "deepseek"

[profiles.deepseek]
base_url = "http://h/v1"
model = "deepseek-chat"
api_key_env = "DEEPSEEK_API_KEY"
location = "cloud"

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

[mobile]
enabled = true
host = "0.0.0.0"
port = 8000
""",
        encoding="utf-8",
    )
    (config_dir / "secrets.env").write_text("DEEPSEEK_API_KEY=test-key\n", encoding="utf-8")
    (config_dir / "column_mapping.yaml").write_text(
        _default_mapping_file(tmp_path).read_text(encoding="utf-8"), encoding="utf-8"
    )
    _make_ledger(tmp_path / "l.xlsx")
    return load_settings(tmp_path)


def _app(tmp_path):
    worker = FakeWorker()
    app = create_app(
        settings=_settings(tmp_path),
        provider=ScriptedProvider([ChatReply("ok", [], {})]),
        inbox_worker=worker,
    )
    return app, worker


def _local(app):
    return TestClient(
        app,
        base_url="http://127.0.0.1:8000",
        client=("127.0.0.1", 50000),
        headers={CSRF_HEADER: CSRF_VALUE},
    )


def _pending_item(app, item_id="i1", record=None):
    app.state.inbox.create(item_id, "a.jpg")
    return app.state.inbox.update(
        item_id,
        status="pending_confirmation",
        record=record or {"invoice_number": "123", "invoice_code": "044"},
    )


def _seed_ledger_row(ledger, values):
    wb = load_workbook(ledger)
    wb.active.append(values)
    wb.save(ledger)


def _fixture(tmp_path):
    app, worker = _app(tmp_path)
    return app, worker, tmp_path / "l.xlsx"


def test_list_excludes_ocr_text_and_detail_includes_it(tmp_path):
    app, _, _ = _fixture(tmp_path)
    _pending_item(app)
    app.state.inbox.update("i1", ocr_text="发票号码 123")
    local = _local(app)
    listed = local.get("/api/inbox").json()["items"][0]
    assert "ocr_text" not in listed
    detail = local.get("/api/inbox/i1").json()
    assert detail["ocr_text"] == "发票号码 123"


def test_confirm_writes_row_and_marks_confirmed(tmp_path):
    app, _, ledger = _fixture(tmp_path)
    _pending_item(app)
    r = _local(app).post("/api/inbox/i1/confirm", json={"record": {"invoice_number": "123", "invoice_code": "044"}})
    data = r.json()
    assert data["status"] == "confirmed" and data["row"] == 2
    assert app.state.inbox.get("i1").status == "confirmed"
    assert load_workbook(ledger).active.max_row == 2


def test_confirm_duplicate_rejects_without_adding_row(tmp_path):
    app, _, ledger = _fixture(tmp_path)
    _seed_ledger_row(ledger, ["123", "044", None, "某公司", 100, 13, 113])
    _pending_item(app)
    data = _local(app).post("/api/inbox/i1/confirm", json={"record": {"invoice_number": "123", "invoice_code": "044"}}).json()
    assert data["status"] == "duplicate"
    assert load_workbook(ledger).active.max_row == 2
    assert app.state.inbox.get("i1").status == "pending_confirmation"


def test_confirm_audit_blocked_returns_409_and_keeps_pending(tmp_path):
    app, _, ledger = _fixture(tmp_path)
    _add_bar_chart(ledger)
    _pending_item(app)
    r = _local(app).post("/api/inbox/i1/confirm", json={"record": {"invoice_number": "9", "invoice_code": "0"}})
    assert r.status_code == 409
    assert "图表" in r.json()["detail"] or "拒绝" in r.json()["detail"]
    assert app.state.inbox.get("i1").status == "pending_confirmation"


def test_confirm_missing_invoice_number_rejected(tmp_path):
    app, _, ledger = _fixture(tmp_path)
    _pending_item(app)
    r = _local(app).post("/api/inbox/i1/confirm", json={"record": {"seller_name": "某公司"}})
    assert r.status_code in (400, 409)
    assert load_workbook(ledger).active.max_row == 1


def test_reject_and_retry(tmp_path):
    app, worker, _ = _fixture(tmp_path)
    _pending_item(app)
    assert _local(app).post("/api/inbox/i1/reject").json()["status"] == "dismissed"
    app.state.inbox.create("i2", "b.jpg")
    app.state.inbox.update("i2", status="failed", error="x")
    assert _local(app).post("/api/inbox/i2/retry").json()["status"] == "uploaded"
    assert worker.enqueued == ["i2"]


def test_image_endpoint_serves_upload_and_rejects_unknown(tmp_path):
    app, _, _ = _fixture(tmp_path)
    _pending_item(app)
    uploads = tmp_path / "data/uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    (uploads / "i1.jpg").write_bytes(b"img")
    r = _local(app).get("/api/images/i1")
    assert r.status_code == 200 and r.content == b"img"
    assert _local(app).get("/api/images/nope").status_code == 404


def test_concurrent_decisions_cannot_write_two_edits_of_one_item(tmp_path, monkeypatch):
    app, _, ledger = _fixture(tmp_path)
    _pending_item(app)
    entered = threading.Event()
    release = threading.Event()
    execute = app.state.registry.execute_confirmed

    def delayed(name, record):
        if record["invoice_number"] == "first":
            entered.set()
            assert release.wait(5)
        return execute(name, record)

    def confirm(number):
        return _local(app).post("/api/inbox/i1/confirm", json={"record": {"invoice_number": number}})

    monkeypatch.setattr(app.state.registry, "execute_confirmed", delayed)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(confirm, "first")
        assert entered.wait(5)
        second = pool.submit(confirm, "second")
        try:
            second.result(timeout=0.5)
        except TimeoutError:
            pass  # 串行处理时，第二个决定要等第一个保存结果。
        finally:
            release.set()
        assert first.result().status_code == 200
        assert second.result().status_code == 409
    assert load_workbook(ledger).active.max_row == 2
