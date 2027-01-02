import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from backend.invoice.ocr import CachedOcrEngine
from backend.invoice import sheet
from backend.invoice.schema import InvoiceRecord
from backend.invoice.sheet import AppendResult, append_record
from backend.providers.openai_compat import OpenAICompatProvider
from conftest import _make_ledger


class _Resp:
    status_code = 200

    def __init__(self, payload):
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


class _SlowHttp:
    def __init__(self):
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()

    def post(self, url, json=None, headers=None, timeout=None):
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(0.05)
        with self.lock:
            self.active -= 1
        return _Resp({"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})


class _SlowEngine:
    def __init__(self):
        self.calls = 0
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()

    def recognize(self, image_path):
        with self.lock:
            self.calls += 1
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(0.05)
        with self.lock:
            self.active -= 1
        return ["发票号码 123"]


def test_provider_serializes_http_calls():
    http = _SlowHttp()
    p = OpenAICompatProvider("http://h/v1", "", "m", http=http)
    threads = [threading.Thread(target=lambda: p.chat([{"role": "user", "content": "hi"}])) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert http.max_active == 1


def test_cached_ocr_serializes_same_image(tmp_path):
    engine = _SlowEngine()
    cached = CachedOcrEngine(engine, tmp_path / "cache")
    img = tmp_path / "inv.jpg"
    img.write_bytes(b"x")
    threads = [threading.Thread(target=lambda: cached.recognize(img)) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert engine.calls == 1 and engine.max_active == 1


def test_append_record_holds_ledger_lock(tmp_path, monkeypatch):
    active = 0
    max_active = 0
    lock = threading.Lock()

    def fake_locked(*args, **kwargs):
        nonlocal active, max_active
        with lock:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return AppendResult("written", 2, "ok")

    monkeypatch.setattr("backend.invoice.sheet._append_record_locked", fake_locked)
    threads = [
        threading.Thread(target=lambda: append_record(Path("x.xlsx"), {}, InvoiceRecord(), Path("bk")))
        for _ in range(2)
    ]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert max_active == 1


def test_background_lookup_releases_workbook_before_replace(tmp_path, monkeypatch):
    ledger = _make_ledger(tmp_path / "ledger.xlsx")
    mapping = {"invoice_number": "发票号码"}
    reading = threading.Event()
    release = threading.Event()
    load = sheet.load_workbook

    def wait_while_open(*args, **kwargs):
        if not reading.is_set():
            with ledger.open("rb"):
                reading.set()
                assert release.wait(5)
        return load(*args, **kwargs)

    monkeypatch.setattr(sheet, "load_workbook", wait_while_open)
    with ThreadPoolExecutor(max_workers=2) as pool:
        lookup = pool.submit(sheet.find_existing, ledger, mapping, None, "123")
        assert reading.wait(5)
        write = pool.submit(append_record, ledger, mapping, InvoiceRecord(invoice_number="123"), tmp_path / "bk")
        try:
            write.result(timeout=0.5)
        except TimeoutError:
            pass
        finally:
            release.set()
        assert lookup.result() is None
        assert write.result().status == "written"
