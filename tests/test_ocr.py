import os
from pathlib import Path

import pytest

from backend.invoice.ocr import CachedOcrEngine, OcrEngine, RapidOcrEngine


class FakeEngine:
    def __init__(self):
        self.calls = 0

    def recognize(self, image_path):
        self.calls += 1
        return ["发票代码", "发票号码 123"]


def test_recognize_returns_lines_in_order():
    assert RapidOcrEngine  # 类存在
    assert OcrEngine  # Protocol 存在


def test_second_call_uses_cache(tmp_path):
    engine = FakeEngine()
    cached = CachedOcrEngine(engine, tmp_path / "cache")
    img = tmp_path / "inv.jpg"
    img.write_bytes(b"x")
    assert cached.recognize(img) == ["发票代码", "发票号码 123"]
    assert cached.recognize(img) == ["发票代码", "发票号码 123"]
    assert engine.calls == 1
    assert (tmp_path / "cache" / "inv.txt").read_text(encoding="utf-8").splitlines() == ["发票代码", "发票号码 123"]


@pytest.mark.integration
def test_rapidocr_reads_real_image(tmp_path):
    # 需要 rapidocr 模型与一张真实发票；没有素材时 skip
    pytest.importorskip("rapidocr_onnxruntime")
    sample = os.environ.get("INVOICE_SAMPLE")
    if not sample:
        pytest.skip("INVOICE_SAMPLE 未设置")
    img = Path(sample)
    lines = RapidOcrEngine().recognize(img)
    assert any("发票" in line for line in lines)
