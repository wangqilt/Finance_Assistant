from decimal import Decimal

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
