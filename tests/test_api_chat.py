import json

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.config import load_settings
from backend.main import create_app
from backend.providers.openai_compat import ChatReply, ToolCall
from conftest import ScriptedProvider, _default_mapping_file, _make_ledger


def _settings(tmp_path, ledger):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    sheet_path = str(ledger).replace("\\", "/")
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
""",
        encoding="utf-8",
    )
    (config_dir / "secrets.env").write_text("DEEPSEEK_API_KEY=test-key\n", encoding="utf-8")
    (config_dir / "column_mapping.yaml").write_text(
        _default_mapping_file(tmp_path).read_text(encoding="utf-8"), encoding="utf-8"
    )
    return load_settings(tmp_path)


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / "l.xlsx"
    _make_ledger(path)
    return path


@pytest.fixture
def provider():
    return ScriptedProvider([
        ChatReply(None, [ToolCall(
            "c1",
            "append_invoice",
            json.dumps({"invoice_number": "123", "invoice_code": "044"}),
        )], {}),
        ChatReply("已归档", [], {}),
    ])


@pytest.fixture
def client(tmp_path, ledger, provider):
    return TestClient(create_app(settings=_settings(tmp_path, ledger), provider=provider))


@pytest.fixture
def sid(client):
    return client.post("/api/sessions", json={"title": "t"}).json()["session_id"]


@pytest.fixture
def action_id(client, sid):
    data = client.post(f"/api/sessions/{sid}/chat", json={"text": "归档这张"}).json()
    return data["pending"]["action_id"]


def test_chat_returns_text(tmp_path):
    app = create_app(
        settings=_settings(tmp_path, tmp_path / "l.xlsx"),
        provider=ScriptedProvider([ChatReply("你好", [], {})]),
    )
    client = TestClient(app)
    sid = client.post("/api/sessions", json={"title": "t"}).json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/chat", json={"text": "hi"})
    assert r.json()["content"] == "你好" and r.json()["pending"] is None


def test_chat_returns_pending_card_for_append(client, ledger, sid):
    data = client.post(f"/api/sessions/{sid}/chat", json={"text": "归档这张"}).json()
    assert data["pending"]["tool"] == "append_invoice"
    assert data["pending"]["preview"]["invoice_number"] == "123"
    assert load_workbook(ledger).active.max_row == 1        # 未确认前不写入


def test_confirm_writes_row_and_resumes(client, ledger, action_id, sid):
    data = client.post(f"/api/sessions/{sid}/confirm",
                       json={"action_id": action_id, "record": {"invoice_number": "123", "invoice_code": "044"}}).json()
    assert data["written"] is True
    assert data["content"] == "已归档"
    assert load_workbook(ledger).active.max_row == 2


def test_reject_writes_nothing_and_resumes(client, ledger, action_id, sid):
    r = client.post(f"/api/sessions/{sid}/reject", json={"action_id": action_id})
    assert load_workbook(ledger).active.max_row == 1
    assert r.json()["content"] == "已归档"


def test_confirm_with_unknown_action_returns_404(client, sid):
    r = client.post(f"/api/sessions/{sid}/confirm", json={"action_id": "nope", "record": {}})
    assert r.status_code == 404


def test_handoff_returns_markdown_and_writes_file(tmp_path):
    ledger = tmp_path / "l.xlsx"
    _make_ledger(ledger)
    provider = ScriptedProvider([ChatReply("# 交接\n- 无未决事项", [], {})])
    app = create_app(settings=_settings(tmp_path, ledger), provider=provider)
    client = TestClient(app)
    sid = client.post("/api/sessions", json={"title": "t"}).json()["session_id"]
    data = client.post(f"/api/sessions/{sid}/handoff").json()
    assert data["markdown"]
    assert (tmp_path / "data/sessions" / sid / "handoff.md").exists()


def test_chat_with_image_id_prefixes_message(client, sid):
    client.post(f"/api/sessions/{sid}/chat", json={"text": "归档", "image_id": "img1"})
    msgs = client.get(f"/api/sessions/{sid}/messages").json()["messages"]
    assert any(m["role"] == "user" and "image_id=img1" in m["content"] for m in msgs)
