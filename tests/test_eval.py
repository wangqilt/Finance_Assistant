from decimal import Decimal

import pytest

from backend.invoice.eval import (
    compare_record,
    format_report_markdown,
    normalize_for_compare,
    ocr_recall,
    run_eval,
)
from backend.invoice.schema import InvoiceRecord
from backend.providers.openai_compat import ChatReply
from conftest import FakeEngine, ScriptedProvider
from scripts import run_eval as cli


def test_normalize_for_compare_unifies_amount_date_fullwidth():
    assert normalize_for_compare(Decimal("1234.5")) == "1234.50"
    assert normalize_for_compare("¥1,234.50") == "1234.50"
    assert normalize_for_compare("2026年1月5日") == "2026-01-05"
    assert normalize_for_compare(None) == ""


def test_compare_record_ignores_unlabelled_and_empty_expected_fields():
    exp = {"invoice_number": "123", "total": "113.00", "seller_name": None}
    actual = InvoiceRecord(invoice_number="123", total="113.0", seller_name="某公司")
    assert compare_record(exp, actual) == {"invoice_number": True, "total": True}


def test_ocr_recall_flags_value_lost_by_ocr():
    assert ocr_recall("发票号码 12345678", {"invoice_number": "12345678"}) == {"invoice_number": True}
    assert ocr_recall("发票号码 12 345678", {"invoice_number": "12345678"}) == {"invoice_number": True}  # 空白不计
    assert ocr_recall("发票号码 999", {"invoice_number": "12345678"}) == {"invoice_number": False}


def test_run_eval_counts_field_accuracy(tmp_path):
    # 2 张图，1 张正确 1 张号码错 -> accuracy 0.5
    (tmp_path / "a.jpg").write_bytes(b"x")
    (tmp_path / "b.jpg").write_bytes(b"x")
    cases = [
        {"image": "a.jpg", "expected": {"invoice_number": "123"}},
        {"image": "b.jpg", "expected": {"invoice_number": "456"}},
    ]
    provider = ScriptedProvider([
        ChatReply('{"invoice_number": "123"}', [], {}),
        ChatReply('{"invoice_number": "999"}', [], {}),
    ])
    report = run_eval(cases, provider, FakeEngine(["发票号码 123"]), tmp_path)
    assert report.cases == 2
    assert report.field_accuracy["invoice_number"] == 0.5
    assert "invoice_number" in format_report_markdown(report)


def test_comparison_and_ocr_recall_normalize_both_sides():
    fields = {"total": 113, "issue_date": "20260105"}
    expected = {"total": True, "issue_date": True}
    assert compare_record(fields, InvoiceRecord(total="113.00", issue_date="2026-01-05")) == expected
    assert ocr_recall("开票 2026年1月5日\n合计 113元", fields) == expected
    assert ocr_recall("总计 1,113.00", {"total": "113.00"}) == {"total": False}


def test_ocr_recall_keeps_adjacent_number_and_date_separate():
    assert ocr_recall("2026-01-05\n113.00", {"issue_date": "2026-01-05"}) == {"issue_date": True}
    assert ocr_recall("红字 -￥1,234.50元", {"total": "-1234.50"}) == {"total": True}


@pytest.mark.parametrize("labels", [{}, {"total": None}, {"not_a_field": "x"}])
def test_invalid_gold_cannot_score_a_perfect_match(tmp_path, labels):
    provider = ScriptedProvider([ChatReply("{}")])
    with pytest.raises(ValueError, match="标注"):
        run_eval([{"image": "a.jpg", "expected": labels}], provider, FakeEngine(), tmp_path)
    assert provider.calls == 0


def test_eval_checks_all_profiles_before_running_ocr(tmp_path, monkeypatch, capsys):
    (tmp_path / "config").mkdir()
    (tmp_path / "config/config.toml").write_text(
        '[active]\nprofile="offline"\n[privacy]\nmode="local_only"\n'
        '[profiles.offline]\nbase_url="http://localhost/v1"\nmodel="demo"\nlocation="local"\n'
        '[profiles.remote]\nbase_url="http://example.invalid/v1"\nmodel="demo"\nlocation="cloud"\n',
        encoding="utf-8",
    )
    cases = tmp_path / "gold.json"
    cases.write_text('{"a.jpg":{"total":"13.00"}}', encoding="utf-8")
    monkeypatch.setenv("FINANCE_ASSISTANT_HOME", str(tmp_path))
    monkeypatch.setattr(cli, "RapidOcrEngine", lambda: pytest.fail("不允许启动 OCR"))
    assert cli.main(["--cases", str(cases), "--profiles", "offline,remote"]) == 1
    assert "local_only" in capsys.readouterr().out
