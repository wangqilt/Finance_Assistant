from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Protocol


class OcrEngine(Protocol):
    def recognize(self, image_path: Path) -> list[str]:
        ...


class RapidOcrEngine:
    def __init__(self) -> None:
        from rapidocr_onnxruntime import RapidOCR

        self._ocr = RapidOCR()

    def recognize(self, image_path: Path) -> list[str]:
        result, _ = self._ocr(str(image_path))
        if not result:
            return []

        # RapidOCR 已按阅读顺序排好同行文本，按左上角 y 再排序会把值放到字段名前。
        return [str(item[1]) for item in result if item[0] is not None]


class CachedOcrEngine:
    def __init__(self, engine: OcrEngine, cache_dir: Path):
        self.engine = engine
        self.cache_dir = Path(cache_dir)
        self._lock = threading.Lock()

    def recognize(self, image_path: Path) -> list[str]:
        with self._lock:
            return self._recognize(image_path)

    def _recognize(self, image_path: Path) -> list[str]:
        image_path = Path(image_path)
        cache_path = self.cache_dir / f"{image_path.stem}.txt"
        digest_path = cache_path.with_suffix(".sha256")
        with image_path.open("rb") as image:
            digest = hashlib.file_digest(image, "sha256").hexdigest()
        if cache_path.is_file() and digest_path.is_file() and digest_path.read_text(encoding="ascii") == digest:
            return cache_path.read_text(encoding="utf-8").splitlines()

        lines = list(self.engine.recognize(image_path))
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        content = "\n".join(lines)
        if lines:
            content += "\n"
        digest_path.unlink(missing_ok=True)
        cache_path.write_text(content, encoding="utf-8")
        digest_path.write_text(digest, encoding="ascii")
        return lines
