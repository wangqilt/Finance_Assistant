import pytest

from backend.inbox.store import InboxStore


def test_create_item_writes_item_json_and_defaults(tmp_path):
    store = InboxStore(tmp_path / "inbox")
    item = store.create("abc123", "IMG_1.jpg")
    assert item.id == "abc123" and item.image_id == "abc123"
    assert item.status == "uploaded"
    assert (tmp_path / "inbox" / "abc123" / "item.json").exists()
    assert store.get("abc123") == item


def test_update_persists_fields_and_timestamp(tmp_path):
    store = InboxStore(tmp_path / "inbox")
    store.create("a", "a.jpg")
    updated = store.update("a", status="pending_confirmation", record={"invoice_number": "1"}, message=None)
    assert updated.status == "pending_confirmation"
    assert store.get("a").record == {"invoice_number": "1"}


def test_list_sorted_newest_first(tmp_path, monkeypatch):
    times = iter(["2026-12-28T10:00:00+08:00", "2026-12-28T10:01:00+08:00"])
    monkeypatch.setattr("backend.inbox.store._now", lambda: next(times))
    store = InboxStore(tmp_path / "inbox")
    store.create("old", "old.jpg")
    store.create("new", "new.jpg")
    assert [i.id for i in store.list()] == ["new", "old"]


def test_reset_stale_requeues_processing_only(tmp_path):
    store = InboxStore(tmp_path / "inbox")
    store.create("a", "a.jpg"); store.update("a", status="processing")
    store.create("b", "b.jpg"); store.update("b", status="confirmed")
    assert store.reset_stale() == 1
    assert store.get("a").status == "uploaded"
    assert store.get("b").status == "confirmed"


def test_unknown_item_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        InboxStore(tmp_path).get("nope")
