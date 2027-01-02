from decimal import Decimal

from backend.invoice.extract import build_extraction_prompt, extract_invoice
from backend.providers.openai_compat import ChatReply
from conftest import ScriptedProvider

GOOD = '{"invoice_number": "12345678", "issue_date": "2026年1月5日", "total": "¥113.00"}'


def test_extract_parses_valid_json():
    p = ScriptedProvider([ChatReply("```json\n" + GOOD + "\n```", [], {})])
    res = extract_invoice("发票号码 12345678", p)
    assert res.error is None
    assert res.record.invoice_number == "12345678"
    assert res.record.issue_date == "2026-01-05"
    assert res.record.total == Decimal("113.00")


def test_extract_retries_once_on_invalid_json():
    p = ScriptedProvider([ChatReply("不是 JSON", [], {}), ChatReply(GOOD, [], {})])
    res = extract_invoice("发票号码 12345678", p)
    assert res.error is None and res.record.invoice_number == "12345678"
    assert p.calls == 2


def test_extract_returns_error_after_retries():
    # Review Focus 1：识别不出时必须给出明确 error，且所有字段为空
    p = ScriptedProvider([ChatReply("抱歉", [], {}), ChatReply("抱歉", [], {})])
    res = extract_invoice("随便一段文字", p)
    assert res.error is not None and "抽取失败" in res.error
    assert all(v is None for v in res.record.model_dump().values())


def test_extract_prompt_contains_field_labels_and_no_invention_rule():
    prompt = build_extraction_prompt("发票代码 044001900111")
    assert "发票号码" in prompt and "不得编造" in prompt
    assert "发票代码 044001900111" in prompt


def test_ambiguous_or_invalid_fields_trigger_repair():
    for invalid in ('{"total":"12","total":"21"}', '{"total":"1,23"}', '{"issue_date":"2026-02-30"}'):
        provider = ScriptedProvider([ChatReply(invalid), ChatReply(GOOD)])
        result = extract_invoice("发票 12345678", provider)
        assert provider.calls == 2 and result.record.total == Decimal("113.00")


def test_blank_ocr_does_not_ask_model_to_invent_a_record():
    provider = ScriptedProvider([ChatReply(GOOD)])
    result = extract_invoice(" \n ", provider)
    assert provider.calls == 0
    assert result.error and result.record.invoice_number is None
