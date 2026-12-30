from pathlib import Path

from backend.inbox.store import InboxStore
from backend.inbox.worker import InboxProcessResult, InboxProcessor, InboxWorker
from backend.providers.openai_compat import ChatReply
from conftest import FakeEngine, ScriptedProvider


def _item(tmp_path):
    return InboxStore(tmp_path / "inbox").create("i1", "a.jpg")


def test_processor_valid_invoice_returns_pending_and_duplicate(tmp_path):
    p = ScriptedProvider([ChatReply('{"invoice_number": "123", "total": "113"}', [], {})])
    proc = InboxProcessor(p, FakeEngine(["发票号码 123"]), duplicate_lookup=lambda r: {"发票号码": "123"})
    res = proc(_item(tmp_path), Path("a.jpg"))
    assert res.status == "pending_confirmation"
    assert res.record["invoice_number"] == "123"
    assert res.duplicate == {"发票号码": "123"}


def test_processor_all_null_record_fails(tmp_path):
    p = ScriptedProvider([ChatReply("{}", [], {})])
    res = InboxProcessor(p, FakeEngine(["随便"]), duplicate_lookup=lambda r: None)(_item(tmp_path), Path("a.jpg"))
    assert res.status == "failed" and "未识别到发票字段" in res.error


def test_processor_extraction_error_fails(tmp_path):
    p = ScriptedProvider([ChatReply("不是 JSON", [], {}), ChatReply("还是不是", [], {})])
    res = InboxProcessor(p, FakeEngine(["文字"]), duplicate_lookup=lambda r: None)(_item(tmp_path), Path("a.jpg"))
    assert res.status == "failed" and "抽取失败" in res.error


def test_worker_processes_item_and_updates_status(tmp_path):
    store = InboxStore(tmp_path / "inbox")
    store.create("i1", "a.jpg")
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    (uploads / "i1.jpg").write_bytes(b"x")
    proc = lambda item, path: InboxProcessResult(status="pending_confirmation", record={"invoice_number": "1"})
    worker = InboxWorker(store, uploads, proc)
    worker.enqueue("i1")
    assert worker.process_once() is True
    item = store.get("i1")
    assert item.status == "pending_confirmation" and item.record == {"invoice_number": "1"}


def test_worker_missing_image_marks_failed(tmp_path):
    store = InboxStore(tmp_path / "inbox")
    store.create("i1", "a.jpg")
    worker = InboxWorker(store, tmp_path / "uploads", lambda i, p: InboxProcessResult("failed", error="x"))
    worker.enqueue("i1")
    assert worker.process_once() is True
    assert store.get("i1").status == "failed" and "图片" in store.get("i1").error


def test_enqueue_pending_only_enqueues_uploaded(tmp_path):
    store = InboxStore(tmp_path / "inbox")
    store.create("a", "a.jpg")
    store.create("b", "b.jpg")
    store.update("b", status="confirmed")
    worker = InboxWorker(store, tmp_path, lambda i, p: InboxProcessResult("failed", error="x"))
    assert worker.enqueue_pending() == 1
    assert worker.process_once() is True
    assert worker.process_once() is False
