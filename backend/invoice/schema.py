from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

FIELD_LABELS: dict[str, str] = {
    "invoice_type": "发票类型",
    "invoice_code": "发票代码",
    "invoice_number": "发票号码",
    "issue_date": "开票日期",
    "buyer_name": "购买方名称",
    "buyer_tax_id": "购买方税号",
    "seller_name": "销售方名称",
    "seller_tax_id": "销售方税号",
    "items": "项目名称",
    "amount_excl_tax": "金额(不含税)",
    "tax_rate": "税率",
    "tax_amount": "税额",
    "total": "价税合计",
}


def _nfkc(value: Any) -> str:
    return unicodedata.normalize("NFKC", str(value))


def normalize_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()

    text = _nfkc(value).strip()
    if not text:
        return None

    if re.fullmatch(r"\d{8}", text):
        try:
            return datetime.strptime(text, "%Y%m%d").date().isoformat()
        except ValueError:
            return None

    text = text.replace("年", "-").replace("月", "-").replace("日", "")
    text = re.sub(r"[./]", "-", text)
    text = re.sub(r"-+", "-", text).strip("- ")
    parts = text.split("-")
    if len(parts) != 3:
        return None
    try:
        year, month, day = (int(part) for part in parts)
        return date(year, month, day).isoformat()
    except (TypeError, ValueError):
        return None


def normalize_amount(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        raw = value
    else:
        text = _nfkc(value).strip()
        if not text:
            return None
        for token in ("¥", "￥", ",", "元"):
            text = text.replace(token, "")
        text = re.sub(r"\s+", "", text)
        if not text:
            return None
        try:
            raw = Decimal(text)
        except InvalidOperation:
            return None

    try:
        if not raw.is_finite():
            return None
        return raw.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None


def _format_number(value: Decimal) -> str:
    normalized = value.normalize()
    if normalized == normalized.to_integral_value():
        return str(int(normalized))
    return format(normalized, "f")


def normalize_tax_rate(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None

    if isinstance(value, (int, float, Decimal)):
        number = Decimal(str(value))
        if number <= 1:
            number *= 100
        return f"{_format_number(number)}%"

    text = _nfkc(value).strip()
    if not text:
        return None

    if text.endswith("%"):
        try:
            number = Decimal(text[:-1].strip())
        except InvalidOperation:
            return None
        return f"{_format_number(number)}%"

    try:
        number = Decimal(text)
    except InvalidOperation:
        return text

    if number <= 1:
        number *= 100
    return f"{_format_number(number)}%"


def _normalize_tax_rate_validator(value: Any) -> Any:
    if value is None:
        return None
    return normalize_tax_rate(value)


class InvoiceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_type: str | None = None
    invoice_code: str | None = None
    invoice_number: str | None = None
    issue_date: str | None = None
    buyer_name: str | None = None
    buyer_tax_id: str | None = None
    seller_name: str | None = None
    seller_tax_id: str | None = None
    items: str | None = None
    amount_excl_tax: Decimal | None = None
    tax_rate: str | None = None
    tax_amount: Decimal | None = None
    total: Decimal | None = None

    @field_validator("issue_date", mode="before")
    @classmethod
    def _validate_issue_date(cls, value: Any) -> str | None:
        return normalize_date(value)

    @field_validator("amount_excl_tax", "tax_amount", "total", mode="before")
    @classmethod
    def _validate_amount(cls, value: Any) -> Decimal | None:
        return normalize_amount(value)

    @field_validator("tax_rate", mode="before")
    @classmethod
    def _validate_tax_rate(cls, value: Any) -> str | None:
        return _normalize_tax_rate_validator(value)
