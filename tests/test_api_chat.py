import json

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.config import load_settings
from backend.main import create_app
from backend.providers.openai_compat import ChatReply, ProviderError, ToolCall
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
    assert r.json()["written"] is False and "取消" in r.json()["message"]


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


def test_pending_action_belongs_to_one_session_and_blocks_new_chat(client, ledger, action_id, sid):
    other = client.post("/api/sessions", json={"title": "另一会话"}).json()["session_id"]
    body = {"action_id": action_id, "record": {"invoice_number": "123"}}
    assert client.post(f"/api/sessions/{other}/confirm", json=body).status_code == 404
    assert client.post(f"/api/sessions/{other}/reject", json=body).status_code == 404
    assert client.post(f"/api/sessions/{sid}/chat", json={"text": "下一条"}).status_code == 409
    assert client.get(f"/api/sessions/{sid}/messages").json()["pending"]["action_id"] == action_id
    assert client.post(f"/api/sessions/{sid}/reject", json=body).status_code == 200
    assert client.post(f"/api/sessions/{sid}/confirm", json=body).status_code == 404
    assert load_workbook(ledger).active.max_row == 1


def test_invalid_input_keeps_pending_card_for_correction(client, ledger, action_id, sid):
    url = f"/api/sessions/{sid}/confirm"
    for record in ({"seller_name": "缺少号码"}, {"invoice_number": "123", "total": "1,23"}):
        response = client.post(url, json={"action_id": action_id, "record": record})
        assert response.status_code in (400, 409)
        assert response.json()["detail"]
        assert load_workbook(ledger).active.max_row == 1
    response = client.post(url, json={"action_id": action_id, "record": {"invoice_number": "123", "total": "1.23"}})
    assert response.json()["written"] is True
    assert load_workbook(ledger).active["G2"].value == 1.23


def test_restart_restores_pending_and_resumes_remaining_calls_in_order(tmp_path, ledger):
    settings = _settings(tmp_path, ledger)
    calls = [
        ToolCall("first", "append_invoice", '{"invoice_number":"011"}'),
        ToolCall("read", "find_invoice", '{"invoice_number":"011"}'),
        ToolCall("second", "append_invoice", '{"invoice_number":"022"}'),
    ]
    first = TestClient(create_app(settings, ScriptedProvider([ChatReply(None, calls)])))
    sid = first.post("/api/sessions", json={}).json()["session_id"]
    url = f"/api/sessions/{sid}"
    pending = first.post(url + "/chat", json={"text": "两张"}).json()["pending"]
    provider = ScriptedProvider([ChatReply("完成")])
    client = TestClient(create_app(settings, provider))
    assert client.get(url + "/messages").json()["pending"] == pending
    assert load_workbook(ledger).active.max_row == 1
    result = client.post(url + "/confirm", json={"action_id": pending["action_id"], "record": pending["preview"]}).json()
    assert result["written"] and provider.calls == 0
    second = result["pending"]
    assert second["preview"]["invoice_number"] == "022"
    assert client.post(url + "/reject", json={"action_id": second["action_id"]}).json()["pending"] is None
    assert load_workbook(ledger).active.max_row == 2
    history = client.get(url + "/messages").json()
    assert history["pending"] is None
    results = [m for m in history["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in results] == ["first", "read", "second"]
    assert json.loads(results[1]["content"])["exists"] is True
    assert provider.calls == 1


def test_followup_pending_and_turn_limit_survive_decisions(tmp_path, ledger):
    settings = _settings(tmp_path, ledger)
    settings.max_turns = 2
    provider = ScriptedProvider([
        ChatReply(None, [ToolCall("a", "append_invoice", '{"invoice_number":"1"}')]),
        ChatReply(None, [ToolCall("b", "append_invoice", '{"invoice_number":"2"}')]),
    ])
    client = TestClient(create_app(settings, provider))
    sid = client.post("/api/sessions", json={}).json()["session_id"]
    url = f"/api/sessions/{sid}"
    first = client.post(url + "/chat", json={"text": "两张"}).json()["pending"]
    second = client.post(url + "/reject", json={"action_id": first["action_id"]}).json()["pending"]
    assert second["preview"]["invoice_number"] == "2"
    last = client.post(url + "/reject", json={"action_id": second["action_id"]}).json()
    assert last["pending"] is None and "上限" in last["content"] and provider.calls == 2


def test_failed_followup_never_reopens_completed_write(client, ledger, sid, action_id, monkeypatch):
    def offline(*args, **kwargs):
        raise ProviderError("模型暂时离线")

    monkeypatch.setattr(client.app.state.provider, "chat", offline)
    body = {"action_id": action_id, "record": {"invoice_number": "123"}}
    url = f"/api/sessions/{sid}"
    result = client.post(url + "/confirm", json=body).json()
    assert result["written"] is True and "离线" in result["followup_error"]
    assert client.get(url + "/messages").json()["pending"] is None
    assert client.post(url + "/confirm", json=body).status_code == 404
    assert load_workbook(ledger).active.max_row == 2
    assert client.post(url + "/chat", json={"text": "继续"}).status_code == 502


def test_restart_mid_batch_resumes_only_unfinished_tools(tmp_path, ledger, monkeypatch):
    settings = _settings(tmp_path, ledger)
    calls = [
        ToolCall("a", "append_invoice", '{"invoice_number":"001"}'),
        ToolCall("b", "find_invoice", '{"invoice_number":"001"}'),
        ToolCall("c", "append_invoice", '{"invoice_number":"002"}'),
    ]
    app = create_app(settings, ScriptedProvider([ChatReply(None, calls)]))
    client = TestClient(app)
    sid = client.post("/api/sessions", json={}).json()["session_id"]
    url = f"/api/sessions/{sid}"
    first = client.post(url + "/chat", json={"text": "归档"}).json()["pending"]

    def interrupted(*args, **kwargs):
        raise RuntimeError("模拟读工具期间进程中断")

    monkeypatch.setattr(app.state.registry, "execute", interrupted)
    body = {"action_id": first["action_id"], "record": first["preview"]}
    with pytest.raises(RuntimeError, match="模拟读工具"):
        client.post(url + "/confirm", json=body)
    assert load_workbook(ledger).active.max_row == 2

    restored = TestClient(create_app(settings, ScriptedProvider([ChatReply("完成")])))
    history = restored.get(url + "/messages").json()
    assert history["pending"] is None and history["interrupted"]
    assert restored.post(url + "/confirm", json=body).status_code == 404
    assert restored.post(url + "/chat", json={"text": "插队"}).status_code == 409
    next_card = restored.post(url + "/resume").json()["pending"]
    assert next_card["preview"]["invoice_number"] == "002"
    assert restored.post(url + "/resume").status_code == 409
    assert restored.post(url + "/reject", json={"action_id": next_card["action_id"]}).status_code == 200
    history = restored.get(url + "/messages").json()
    assert not history["interrupted"]
    assert [m["tool_call_id"] for m in history["messages"] if m["role"] == "tool"] == ["a", "b", "c"]
    assert load_workbook(ledger).active.max_row == 2
