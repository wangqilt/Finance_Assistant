from decimal import Decimal

import pytest
from pydantic import ValidationError

from backend.invoice.schema import (
    FIELD_LABELS,
    InvoiceRecord,
    normalize_amount,
    normalize_date,
    normalize_tax_rate,
)


@pytest.mark.parametrize("raw,expected", [
    ("2026年1月5日", "2026-01-05"), ("2026/01/05", "2026-01-05"),
    ("2026-1-5", "2026-01-05"), (" 20260105 ", "2026-01-05"), ("", None), ("不详", None),
])
def test_normalize_date(raw, expected):
    assert normalize_date(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("¥1,234.50", Decimal("1234.50")), ("１２３４.５", Decimal("1234.50")),
    ("-￥1,234.50元", Decimal("-1234.50")), ("￥-1,234.50", Decimal("-1234.50")),
    (1234.5, Decimal("1234.50")), ("-12.30", Decimal("-12.30")), ("", None), ("ab", None),
])
def test_normalize_amount(raw, expected):
    assert normalize_amount(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    (0.13, "13%"), ("13%", "13%"), ("13", "13%"), ("3％", "3%"), ("免税", "免税"), ("", None),
])
def test_normalize_tax_rate(raw, expected):
    assert normalize_tax_rate(raw) == expected


def test_record_normalizes_on_construction():
    r = InvoiceRecord(invoice_number="123", issue_date="2026年1月5日",
                      amount_excl_tax="1,000.00", total="1130", tax_rate=0.13)
    assert r.issue_date == "2026-01-05"
    assert r.amount_excl_tax == Decimal("1000.00")
    assert r.tax_rate == "13%"


def test_record_forbids_unknown_fields():
    with pytest.raises(ValidationError):
        InvoiceRecord(foo="x")


def test_field_labels_cover_every_field():
    assert set(FIELD_LABELS) == set(InvoiceRecord.model_fields)


@pytest.mark.parametrize("invalid", [
    {"issue_date": "2026-02-30"}, {"total": "1,23"}, {"tax_amount": "一百元"}, {"tax_rate": "NaN"},
])
def test_nonempty_invalid_fields_cannot_disappear_or_change_value(invalid):
    with pytest.raises(ValidationError):
        InvoiceRecord.model_validate(invalid)
