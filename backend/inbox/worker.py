from __future__ import annotations

import queue
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal

from backend.inbox.models import InboxItem
from backend.inbox.store import InboxStore
from backend.invoice.extract import extract_invoice
from backend.invoice.schema import InvoiceRecord
from backend.invoice.sheet import LedgerError


@dataclass
class InboxProcessResult:
    status: Literal["pending_confirmation", "failed"]
    record: dict[str, Any] | None = None
    ocr_text: str | None = None
    error: str | None = None
    duplicate: dict[str, Any] | None = None


class InboxProcessor:
    def __init__(
        self,
        provider: Any,
        ocr: Any,
        duplicate_lookup: Callable[[InvoiceRecord], dict[str, Any] | None],
    ):
        self.provider = provider
        self.ocr = ocr
        self.duplicate_lookup = duplicate_lookup

    def __call__(self, item: InboxItem, image_path: Path) -> InboxProcessResult:
        ocr_text = "\n".join(self.ocr.recognize(image_path))
        extraction = extract_invoice(ocr_text, self.provider)
        if extraction.error:
            return InboxProcessResult(
                status="failed",
                ocr_text=ocr_text,
                error=extraction.error,
            )
        if all(value is None for value in extraction.record.model_dump().values()):
            return InboxProcessResult(
                status="failed",
                ocr_text=ocr_text,
                error="未识别到发票字段",
            )

        duplicate: dict[str, Any] | None = None
        try:
            duplicate = self.duplicate_lookup(extraction.record)
        except LedgerError:
            duplicate = None
        return InboxProcessResult(
            status="pending_confirmation",
            record=extraction.record.model_dump(mode="json"),
            ocr_text=ocr_text,
            duplicate=duplicate,
        )


class InboxWorker:
    def __init__(
        self,
        store: InboxStore,
        uploads_dir: Path,
        processor: Callable[[InboxItem, Path], InboxProcessResult],
    ):
        self.store = store
        self.uploads_dir = Path(uploads_dir)
        self.processor = processor
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._queue.put(None)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def enqueue(self, item_id: str) -> None:
        self._queue.put(item_id)

    def enqueue_pending(self) -> int:
        count = 0
        for item in self.store.list():
            if item.status == "uploaded":
                self.enqueue(item.id)
                count += 1
        return count

    def process_once(self) -> bool:
        try:
            item_id = self._queue.get_nowait()
        except queue.Empty:
            return False
        if item_id is None:
            return False
        self._process_item(item_id)
        return True

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                item_id = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if item_id is None:
                break
            self._process_item(item_id)

    def _process_item(self, item_id: str) -> None:
        try:
            item = self.store.get(item_id)
        except FileNotFoundError:
            return
        self.store.update(item_id, status="processing", error=None)
        matches = sorted(self.uploads_dir.glob(f"{item_id}.*"))
        if not matches:
            self.store.update(item_id, status="failed", error="图片不存在")
            return
        try:
            result = self.processor(item, matches[0])
        except Exception as exc:
            self.store.update(item_id, status="failed", error=f"处理失败: {exc}")
            return
        self.store.update(
            item_id,
            status=result.status,
            record=result.record,
            ocr_text=result.ocr_text,
            error=result.error,
            duplicate=result.duplicate,
        )
