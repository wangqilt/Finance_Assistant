from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from backend.inbox.models import InboxItem


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class InboxStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def _item_path(self, item_id: str) -> Path:
        return self.root / item_id / "item.json"

    def _write(self, item: InboxItem) -> None:
        path = self._item_path(item.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_name("item.json.tmp")
        tmp_path.write_text(
            json.dumps(item.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_path, path)

    def create(self, image_id: str, original_filename: str) -> InboxItem:
        now = _now()
        item = InboxItem(
            id=image_id,
            created_at=now,
            updated_at=now,
            status="uploaded",
            image_id=image_id,
            original_filename=original_filename,
        )
        self._write(item)
        return item

    def get(self, item_id: str) -> InboxItem:
        path = self._item_path(item_id)
        if not path.exists():
            raise FileNotFoundError(f"收件箱条目不存在: {item_id}")
        return InboxItem.model_validate(json.loads(path.read_text(encoding="utf-8")))

    def list(self) -> list[InboxItem]:
        if not self.root.exists():
            return []
        items: list[InboxItem] = []
        for path in self.root.glob("*/item.json"):
            try:
                items.append(InboxItem.model_validate(json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, ValueError):
                continue
        items.sort(key=lambda item: item.created_at, reverse=True)
        return items

    def update(self, item_id: str, **fields: Any) -> InboxItem:
        item = self.get(item_id)
        data = item.model_dump(mode="json")
        data.update(fields)
        data["updated_at"] = _now()
        updated = InboxItem.model_validate(data)
        self._write(updated)
        return updated

    def reset_stale(self) -> int:
        count = 0
        for item in self.list():
            if item.status == "processing":
                self.update(item.id, status="uploaded")
                count += 1
        return count
