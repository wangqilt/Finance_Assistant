from __future__ import annotations

import json
import secrets
from datetime import datetime
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class SessionStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _session_dir(self, session_id: str) -> Path:
        return self.root / session_id

    def _require_session(self, session_id: str) -> Path:
        session_dir = self._session_dir(session_id)
        if not (session_dir / "meta.json").exists():
            raise FileNotFoundError(f"会话不存在: {session_id}")
        return session_dir

    def _write_meta(self, session_dir: Path, meta: dict[str, Any]) -> None:
        (session_dir / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _read_meta(self, session_dir: Path) -> dict[str, Any]:
        return json.loads((session_dir / "meta.json").read_text(encoding="utf-8"))

    def create(self, title: str, profile: str, model: str) -> str:
        while True:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            session_id = f"{stamp}-{secrets.token_hex(3)}"
            session_dir = self._session_dir(session_id)
            if not session_dir.exists():
                break

        session_dir.mkdir(parents=True)
        now = _now()
        meta = {
            "id": session_id,
            "title": title,
            "created_at": now,
            "updated_at": now,
            "profile": profile,
            "model": model,
        }
        self._write_meta(session_dir, meta)
        return session_id

    def list(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        if not self.root.exists():
            return items
        for meta_path in self.root.glob("*/meta.json"):
            try:
                items.append(json.loads(meta_path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        items.sort(key=lambda item: item.get("updated_at", ""), reverse=True)
        return items

    def append(self, session_id: str, entry: dict[str, Any]) -> None:
        session_dir = self._require_session(session_id)
        messages_path = session_dir / "messages.jsonl"
        with messages_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        meta = self._read_meta(session_dir)
        meta["updated_at"] = _now()
        self._write_meta(session_dir, meta)

    def messages(self, session_id: str) -> list[dict[str, Any]]:
        session_dir = self._require_session(session_id)
        messages_path = session_dir / "messages.jsonl"
        if not messages_path.exists():
            return []
        result: list[dict[str, Any]] = []
        for line in messages_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                result.append(json.loads(line))
        return result

    def write_handoff(self, session_id: str, markdown: str) -> Path:
        session_dir = self._require_session(session_id)
        path = session_dir / "handoff.md"
        path.write_text(markdown, encoding="utf-8")
        return path

    def read_handoff(self, session_id: str) -> str | None:
        session_dir = self._require_session(session_id)
        path = session_dir / "handoff.md"
        if not path.exists():
            return None
        return path.read_text(encoding="utf-8")
