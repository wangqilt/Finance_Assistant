from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from backend.invoice.extract import extract_invoice
from backend.invoice.schema import InvoiceRecord, normalize_amount, normalize_date

AMOUNT_FIELDS = {"amount_excl_tax", "tax_amount", "total"}


def normalize_for_compare(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        return f"{value:.2f}"
    if isinstance(value, int):
        return str(value)

    text = unicodedata.normalize("NFKC", str(value)).strip()
    if not text:
        return ""

    if any(ch in text for ch in "年月日") or re.fullmatch(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", text):
        date_value = normalize_date(text)
        if date_value is not None:
            return date_value

    if (
        "¥" in text
        or "￥" in text
        or "," in text
        or "元" in text
        or re.fullmatch(r"-?\d+\.\d+", text)
    ):
        amount = normalize_amount(text)
        if amount is not None:
            return f"{amount:.2f}"

    return text


def _normalized_field(field: str, value: Any) -> str:
    if field in AMOUNT_FIELDS:
        amount = normalize_amount(value)
        return f"{amount:.2f}" if amount is not None else ""
    if field == "issue_date":
        return normalize_date(value) or ""
    return normalize_for_compare(value)


def _labelled(value: Any) -> bool:
    return value is not None and bool(str(value).strip())


def compare_record(expected: dict[str, Any], actual: InvoiceRecord) -> dict[str, bool]:
    results: dict[str, bool] = {}
    for field, expected_value in expected.items():
        if not _labelled(expected_value):
            continue
        label = _normalized_field(field, expected_value)
        results[field] = bool(label) and label == _normalized_field(field, getattr(actual, field, None))
    return results


def ocr_recall(ocr_text: str, expected: dict[str, Any]) -> dict[str, bool]:
    text = unicodedata.normalize("NFKC", ocr_text)
    compact = re.sub(r"\s+", "", text)
    amount_text = re.sub(r"¥[ \t]*", "", text)
    amounts = {
        normalize_amount(value) for value in re.findall(
            r"(?<![\d.,])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\d.])", amount_text
        )
    }
    dates = {
        normalize_date(value) for value in re.findall(
            r"(?<!\d)(?:\d{4}[ \t]*[-/.年][ \t]*\d{1,2}[ \t]*[-/.月][ \t]*\d{1,2}日?|\d{8})(?!\d)", text
        )
    }
    results: dict[str, bool] = {}
    for field, expected_value in expected.items():
        if not _labelled(expected_value):
            continue
        if field in AMOUNT_FIELDS:
            amount = normalize_amount(expected_value)
            results[field] = amount is not None and amount in amounts
        elif field == "issue_date":
            date_value = normalize_date(expected_value)
            results[field] = date_value is not None and date_value in dates
        else:
            results[field] = re.sub(r"\s+", "", normalize_for_compare(expected_value)) in compact
    return results


@dataclass
class EvalReport:
    profile: str
    cases: int
    field_accuracy: dict[str, float]
    exact_match_rate: float
    ocr_miss: dict[str, int]


def validate_cases(cases: list[dict[str, Any]]) -> None:
    if not cases:
        raise ValueError("评测集没有标注样本")
    for index, case in enumerate(cases, 1):
        if not isinstance(case, dict) or not isinstance(case.get("image"), str) or not case["image"].strip():
            raise ValueError(f"第 {index} 条标注缺少图片名称")
        labels = case.get("expected")
        if not isinstance(labels, dict) or not any(_labelled(v) for v in labels.values()):
            raise ValueError(f"第 {index} 条标注至少需要一个非空字段")
        for key, value in labels.items():
            if key not in InvoiceRecord.model_fields or (_labelled(value) and not _normalized_field(key, value)):
                raise ValueError(f"第 {index} 条标注字段或值无效：{key}")


def run_eval(cases: list[dict[str, Any]], provider: Any, ocr: Any, image_dir: Path) -> EvalReport:
    validate_cases(cases)
    image_dir = Path(image_dir)
    totals: dict[str, int] = {}
    correct: dict[str, int] = {}
    ocr_miss: dict[str, int] = {}
    exact_count = 0

    for case in cases:
        image_path = image_dir / case["image"]
        ocr_text = "\n".join(ocr.recognize(image_path))
        extraction = extract_invoice(ocr_text, provider)
        expected = case.get("expected", {})
        comparisons = compare_record(expected, extraction.record)
        if comparisons and all(comparisons.values()):
            exact_count += 1
        for field, ok in comparisons.items():
            totals[field] = totals.get(field, 0) + 1
            correct[field] = correct.get(field, 0) + (1 if ok else 0)
        recall = ocr_recall(ocr_text, expected)
        for field, ok in recall.items():
            if not ok:
                ocr_miss[field] = ocr_miss.get(field, 0) + 1

    field_accuracy = {
        field: correct[field] / totals[field] for field in totals if totals[field]
    }
    exact_match_rate = exact_count / len(cases) if cases else 0.0
    return EvalReport(
        profile=str(getattr(provider, "model", "")),
        cases=len(cases),
        field_accuracy=field_accuracy,
        exact_match_rate=exact_match_rate,
        ocr_miss=ocr_miss,
    )


def format_report_markdown(report: EvalReport) -> str:
    lines = [
        "## 评测结果",
        "",
        f"- profile: {report.profile}",
        f"- 用例数: {report.cases}",
        f"- 整张完全一致率: {report.exact_match_rate:.1%}",
        "",
        "| 字段 | 准确率 | OCR 丢失次数 |",
        "|---|---|---|",
    ]
    for field, accuracy in report.field_accuracy.items():
        lines.append(f"| {field} | {accuracy:.1%} | {report.ocr_miss.get(field, 0)} |")
    return "\n".join(lines)
