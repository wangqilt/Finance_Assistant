import pytest

from backend.agent.session import SessionStore


def test_create_and_list_sessions(tmp_path):
    store = SessionStore(tmp_path)
    sid = store.create("归档 12 月发票", "deepseek", "deepseek-chat")
    items = store.list()
    assert items[0]["id"] == sid and items[0]["title"] == "归档 12 月发票"
    assert (tmp_path / sid / "meta.json").exists()


def test_append_and_load_messages_roundtrip_utf8(tmp_path):
    store = SessionStore(tmp_path)
    sid = store.create("t", "deepseek", "deepseek-chat")
    store.append(sid, {"role": "user", "content": "发票 金额 ¥1,234.50"})
    store.append(sid, {"role": "assistant", "content": "好的"})
    msgs = store.messages(sid)
    assert msgs[0]["content"] == "发票 金额 ¥1,234.50"
    assert len((tmp_path / sid / "messages.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    assert store.list()[0]["updated_at"] >= store.list()[0]["created_at"]


def test_handoff_write_and_read(tmp_path):
    store = SessionStore(tmp_path)
    sid = store.create("t", "deepseek", "deepseek-chat")
    path = store.write_handoff(sid, "# 交接\n- 已归档 2 张")
    assert path.name == "handoff.md"
    assert store.read_handoff(sid).startswith("# 交接")


def test_unknown_session_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        SessionStore(tmp_path).messages("nope")
