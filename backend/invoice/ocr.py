from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Protocol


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

        entries: list[tuple[float, float, str]] = []
        for item in result:
            box, text, _score = item[0], item[1], item[2]
            if not box:
                continue
            try:
                x = float(box[0][0])
                y = float(box[0][1])
            except (TypeError, ValueError, IndexError):
                x = y = 0.0
            entries.append((y, x, str(text)))

        entries.sort(key=lambda entry: (entry[0], entry[1]))
        return [entry[2] for entry in entries]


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
        if cache_path.exists():
            return cache_path.read_text(encoding="utf-8").splitlines()

        lines = list(self.engine.recognize(image_path))
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        content = "\n".join(lines)
        if lines:
            content += "\n"
        cache_path.write_text(content, encoding="utf-8")
        return lines
